"""Per-video processing with crash-safe resume.

Each video: fetch audio -> VAD segments are written to the DB with text NULL -> each segment is
transcribed and committed on its own. A crash loses at most the segments in flight; the next
run continues from the NULL rows. Completed videos are never transcribed again.
"""
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from . import db, vad, youtube

TIMESTAMP_METHOD = "silero_vad_segment"  # segment boundaries from VAD; not word-level alignment


class StopRun(Exception):
    pass


class Interrupted(BaseException):
    """Raised in worker threads after Ctrl+C / deadline. BaseException so process_video does not mark the
    video failed: it stays 'processing' and the next run resets it to pending and continues from NULL rows."""


STOP = threading.Event()


def _transcribe_or_stop(asr, wav, a, b):
    if STOP.is_set():
        raise Interrupted()
    return _transcribe_span(asr, wav, a, b)


def quality_flags(text: str, duration_s: float, previous_text: str | None, truncated: bool) -> list[str]:
    """Deterministic checks for likely hallucination or loss. Flagged rows are kept, marked uncertain."""
    flags = []
    if not text.strip():
        flags.append("empty_output")
    if truncated:
        flags.append("truncated")
    # Decoding loop: a chunk repeated 5+ times over 60+ chars. Shorter runs ("لا لا لا لا") are real speech.
    if any(len(m.group(0)) >= 60 for m in re.finditer(r"(.{3,}?)(?:\s*\1){4,}", text)):
        flags.append("repetition_loop")
    if duration_s > 0 and len(text) / duration_s > 30:  # far beyond human speech rate
        flags.append("too_dense")
    if previous_text and len(text) > 10 and text == previous_text:
        flags.append("duplicate_of_previous")
    return flags


def prepare_segments(conn, cfg, video_id, wav, vad_model) -> int:
    """Run VAD once per video and store the (empty) segments; skipped if already stored."""
    n = conn.execute("SELECT COUNT(*) FROM transcript_segments WHERE video_id=?", (video_id,)).fetchone()[0]
    if n:
        return n
    probs = vad_model.probabilities(wav)
    total = vad.wav_duration(wav)
    spans = vad.segment(probs, vad.speech_regions(probs, total_s=total), max_s=cfg.max_segment_s)
    with conn:
        conn.executemany(
            "INSERT INTO transcript_segments(video_id, start_seconds, end_seconds, timestamp_method) VALUES (?,?,?,?)",
            [(video_id, a, b, TIMESTAMP_METHOD) for a, b in spans])
    return len(spans)


def _transcribe_span(asr, wav, a, b, depth=0):
    """Transcribe [a,b]; if the output hit the token cap, split in half and retry (max 2 levels)."""
    r = asr.transcribe(vad.wav_slice(wav, a, b), b - a)
    if r["truncated"] and depth < 2 and b - a > 4:
        mid = round((a + b) / 2, 3)
        return _transcribe_span(asr, wav, a, mid, depth + 1) + _transcribe_span(asr, wav, mid, b, depth + 1)
    return [(a, b, r)]


def transcribe_pending(conn, video_id, wav, asr, workers, on_segment=None):
    rows = conn.execute("SELECT segment_id, start_seconds, end_seconds FROM transcript_segments "
                        "WHERE video_id=? AND text IS NULL ORDER BY start_seconds", (video_id,)).fetchall()
    prev = conn.execute("SELECT text FROM transcript_segments WHERE video_id=? AND text IS NOT NULL "
                        "ORDER BY start_seconds DESC LIMIT 1", (video_id,)).fetchone()
    prev_text = prev[0] if prev else None
    with ThreadPoolExecutor(max(1, workers)) as pool:
        # map keeps order, so duplicate detection and commits happen in timeline order
        for row, parts in zip(rows, pool.map(lambda r: _transcribe_or_stop(asr, wav, r[1], r[2]), rows)):
            with conn:
                if len(parts) > 1:  # truncated segment was re-split: replace the empty row
                    conn.execute("DELETE FROM transcript_segments WHERE segment_id=?", (row[0],))
                for a, b, r in parts:
                    flags = quality_flags(r["text"], b - a, prev_text, r["truncated"])
                    values = (r["text"], r["language"], asr.version, "uncertain" if flags else "raw", ",".join(flags) or None)
                    if len(parts) > 1:
                        conn.execute("INSERT INTO transcript_segments(video_id, start_seconds, end_seconds, timestamp_method, "
                                     "text, language, model_version, review_status, flags) VALUES (?,?,?,?,?,?,?,?,?)",
                                     (video_id, a, b, TIMESTAMP_METHOD) + values)
                    else:
                        conn.execute("UPDATE transcript_segments SET text=?, language=?, model_version=?, review_status=?, "
                                     "flags=? WHERE segment_id=?", values + (row[0],))
                    prev_text = r["text"] or prev_text
            if on_segment:
                on_segment(row[2] - row[1])


def _fill_metadata(conn, video_id, info):
    if not info:
        return
    d = info.get("upload_date")
    with conn:
        conn.execute("UPDATE videos SET publication_date=COALESCE(?, publication_date), "
                     "duration_seconds=COALESCE(?, duration_seconds), title=COALESCE(?, title) WHERE video_id=?",
                     (f"{d[:4]}-{d[4:6]}-{d[6:]}" if d else None, info.get("duration"), info.get("title"), video_id))


class Progress:
    """Prints progress and ETA from the measured real-time factor (processing s per audio s)."""

    def __init__(self, total_audio_s, total_videos):
        self.total, self.videos, self.done_audio, self.done_videos = total_audio_s or 0, total_videos, 0.0, 0
        self.t0 = self.last = time.time()

    def add(self, audio_s):
        self.done_audio += audio_s
        if time.time() - self.last >= 60:  # long livestreams: keep printing inside a video
            self.line("(in progress)")

    def line(self, msg=""):
        self.last = time.time()
        self._print(msg)

    def _print(self, msg):
        el = time.time() - self.t0
        rtf = el / self.done_audio if self.done_audio else None
        eta = f"{(self.total - self.done_audio) * rtf / 3600:.1f} h" if rtf and self.total > self.done_audio else "?"
        rtf_s = f"{rtf:.2f}" if rtf else "?"
        print(f"[{self.done_videos}/{self.videos} videos] speech {self.done_audio/60:.1f} min done | "
              f"RTF {rtf_s} | ETA {eta} {msg}", flush=True)


def process_video(conn, cfg, video_id, asr, vad_model, progress=None, prefetched=None):
    attempt = db.next_attempt(conn, video_id)
    db.set_status(conn, video_id, "processing")
    db.log(conn, video_id, "started", attempt=attempt)
    t0 = time.time()
    try:
        wav, info = prefetched.result() if prefetched else youtube.fetch_audio(
            video_id, cfg.audio_cache, cfg.local_audio_dir, cfg.ffmpeg, cfg.js_runtimes)
        _fill_metadata(conn, video_id, info)
        n = prepare_segments(conn, cfg, video_id, wav, vad_model)
        transcribe_pending(conn, video_id, wav, asr, cfg.slots, progress.add if progress else None)
    except youtube.NotYet as e:
        db.set_status(conn, video_id, "pending")
        db.log(conn, video_id, "not_yet", str(e)[:2000], time.time() - t0, attempt)
        return "not_yet"
    except youtube.Unavailable as e:
        db.set_status(conn, video_id, "unavailable")
        db.log(conn, video_id, "unavailable", str(e)[:2000], time.time() - t0, attempt)
        return "unavailable"
    except youtube.Blocked as e:
        db.set_status(conn, video_id, "pending")  # not the video's fault; try again on a later run
        db.log(conn, video_id, "blocked", str(e)[:2000], time.time() - t0, attempt)
        raise StopRun(f"YouTube is blocking this machine ({e}). Stopping; rerun later with --resume.") from e
    except Exception as e:  # noqa: BLE001 - recorded and retried with --retry-failed
        db.set_status(conn, video_id, "failed")
        db.log(conn, video_id, "failed", f"{type(e).__name__}: {e}"[:2000], time.time() - t0, attempt)
        return "failed"
    db.set_status(conn, video_id, "done")
    db.log(conn, video_id, "done", f"{n} segments", time.time() - t0, attempt)
    wav.unlink(missing_ok=True)  # audio is cheap to re-fetch; disk on long channels is not
    return "done"


def run_queue(conn, cfg, video_ids, asr, vad_model):
    """Process cfg.video_workers videos at a time (one SQLite connection each), fetching the next audio
    while the current ones are transcribed. On the GPU several videos keep the batch full: a single
    short video, or the slow tail of a long one, would leave most of the batch empty."""
    if not video_ids:
        print("Nothing to process.")
        return {}
    marks = ",".join("?" * len(video_ids))
    total = conn.execute(f"SELECT SUM(COALESCE(duration_seconds, 60)) FROM videos WHERE video_id IN ({marks})",
                         video_ids).fetchone()[0]
    progress = Progress(total * 0.85, len(video_ids))  # shortcut: assumes ~85% of a video is speech until measured
    counts, failures_in_row = {}, 0
    fetch = lambda v: youtube.fetch_audio(v, cfg.audio_cache, cfg.local_audio_dir, cfg.ffmpeg, cfg.js_runtimes)

    def job(vid, fetched):
        c = db.connect(cfg.db_path)  # sqlite3 connections must not be shared between threads
        try:
            return vid, process_video(c, cfg, vid, asr, vad_model, progress, fetched)
        finally:
            c.close()

    n = max(1, cfg.video_workers)
    STOP.clear()
    downloads, running, i = {}, set(), 0
    try:
        with ThreadPoolExecutor(n) as downloader, ThreadPoolExecutor(n) as workers:
            def download(k):
                if k < len(video_ids) and k not in downloads:
                    downloads[k] = downloader.submit(fetch, video_ids[k])
            try:
                while i < len(video_ids) or running:
                    while i < len(video_ids) and len(running) < n:
                        download(i)
                        download(i + 1)  # prefetch one ahead
                        running.add(workers.submit(job, video_ids[i], downloads.pop(i)))
                        i += 1
                    done, running = wait(running, return_when=FIRST_COMPLETED)
                    for f in done:
                        vid, status = f.result()  # StopRun / Interrupted from a worker propagate here
                        counts[status] = counts.get(status, 0) + 1
                        progress.done_videos += 1
                        progress.line(f"| {vid}: {status}")
                        failures_in_row = failures_in_row + 1 if status == "failed" else 0
                        if failures_in_row >= cfg.max_consecutive_download_failures:
                            raise StopRun(f"{failures_in_row} failures in a row; stopping so one outage does not fail "
                                          "the whole channel. See processing_logs, then run --retry-failed.")
            except BaseException:
                STOP.set()  # workers stop at their next segment; finished segments are already committed
                for f in downloads.values():
                    f.cancel()
                raise
    finally:
        STOP.clear()  # pools are joined by now: no worker still needs the flag
    return counts


def prepare_video(cfg, video_id, vad_model) -> str:
    """Before renting the GPU: download, run VAD, store the empty segments, and keep the audio as
    16 kHz mono FLAC in local_audio_dir. FLAC is lossless, so the GPU machine decodes exactly the
    samples VAD saw (same timestamps) and never has to contact YouTube."""
    conn = db.connect(cfg.db_path)
    try:
        wav, info = youtube.fetch_audio(video_id, cfg.audio_cache, cfg.local_audio_dir, cfg.ffmpeg, cfg.js_runtimes)
        _fill_metadata(conn, video_id, info)
        n = prepare_segments(conn, cfg, video_id, wav, vad_model)
        cfg.local_audio_dir.mkdir(parents=True, exist_ok=True)
        flac = cfg.local_audio_dir / f"{video_id}.flac"
        if not flac.exists():
            tmp = cfg.local_audio_dir / f"_part_{video_id}"  # must not match the "<id>.*" lookup
            subprocess.run([cfg.ffmpeg, "-nostdin", "-loglevel", "error", "-y", "-i", str(wav),
                            "-c:a", "flac", "-f", "flac", str(tmp)], check=True)
            tmp.replace(flac)
        wav.unlink(missing_ok=True)
        return f"prepared ({n} segments)"
    except youtube.NotYet as e:
        return f"not yet: {e}"
    except youtube.Unavailable as e:
        db.set_status(conn, video_id, "unavailable")
        db.log(conn, video_id, "unavailable", str(e)[:2000])
        return "unavailable"
    except youtube.Blocked as e:
        raise StopRun(f"YouTube is blocking this machine ({e}). Rerun --prepare later; done videos are kept.") from e
    except Exception as e:  # noqa: BLE001 - leave it pending; the next --prepare (or the GPU run) retries
        db.log(conn, video_id, "prepare_failed", f"{type(e).__name__}: {e}"[:2000])
        return f"failed: {type(e).__name__}: {e}"
    finally:
        conn.close()


def has_local_audio(cfg, video_id) -> bool:
    return any(cfg.local_audio_dir.glob(f"{video_id}.*"))


def reset_interrupted(conn) -> int:
    with conn:
        return conn.execute("UPDATE videos SET processing_status='pending' WHERE processing_status='processing'").rowcount


def stdout_utf8():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
