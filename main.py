"""Darija Transcript Engine — YouTube channel -> timestamped, searchable Darija transcripts.

  python main.py --channel URL           discover the channel and transcribe everything pending
  python main.py --channel URL --list    list videos without transcribing
  python main.py --video URL_OR_ID       process one video
  python main.py --resume                continue all pending / interrupted work
  python main.py --retry-failed          retry videos that failed
  python main.py --update [--channel U]  pick up newly published videos, then process them
  python main.py --export                regenerate JSONL/CSV/SRT/TXT/report
  python main.py --search TEXT           full-text search
  python main.py --validate              model + timestamp + speed self-check
  python main.py --prepare               download + VAD everything pending, keep FLAC audio (before renting a GPU)
  python main.py --snapshot FILE         consistent copy of the database (safe while a run is writing)
"""
import argparse
import os
import signal
import sqlite3
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dte import db, export, pipeline, vad, youtube
from dte.config import Config


def acquire_lock(path):
    """One processing run at a time (the systemd timer and a manual run must not collide)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a+")
    try:
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit(f"Another run holds {path}; wait for it to finish.")
    return f  # keep the handle open for the life of the process


def discover(conn, cfg, value, show=False):
    channel, videos, dupes = youtube.list_channel(value, cfg.js_runtimes)
    db.upsert_channel(conn, **channel, tracked=True)
    new = db.add_videos(conn, channel["channel_id"], videos)
    print(f"{channel['channel_name']} ({channel['channel_id']}): {len(videos)} videos found, {new} new, "
          f"{dupes} duplicate listings skipped")
    if show:
        for r in conn.execute("SELECT video_id, kind, duration_seconds, processing_status, title FROM videos "
                              "WHERE channel_id=? ORDER BY rowid", (channel["channel_id"],)):
            dur = f"{r['duration_seconds'] / 60:6.1f} min" if r["duration_seconds"] else "     ? min"
            print(f"{r['video_id']}  {r['kind']:6} {dur}  {r['processing_status']:11} {r['title']}")
    return channel["channel_id"]


def pending_ids(conn, channel_id=None):
    sql = "SELECT video_id FROM videos WHERE processing_status='pending' AND COALESCE(live_status,'') NOT IN ('is_live','is_upcoming')"
    args = ()
    if channel_id:
        sql, args = sql + " AND channel_id=?", (channel_id,)
    return [r[0] for r in conn.execute(sql + " ORDER BY rowid", args)]


def add_single_video(conn, cfg, value):
    vid = youtube.video_id(value)
    if not conn.execute("SELECT 1 FROM videos WHERE video_id=?", (vid,)).fetchone():
        info = youtube.video_info(vid, cfg.js_runtimes)
        db.upsert_channel(conn, info["channel_id"], info.get("channel"), info.get("channel_url"))
        db.add_videos(conn, info["channel_id"], [{"video_id": vid, "title": info.get("title"),
                      "url": f"https://www.youtube.com/watch?v={vid}", "duration_seconds": info.get("duration"),
                      "kind": "short" if "/shorts/" in value else "video", "live_status": info.get("live_status"),
                      "publication_date": None}])
    status = conn.execute("SELECT processing_status FROM videos WHERE video_id=?", (vid,)).fetchone()[0]
    if status == "done":
        print(f"{vid} is already transcribed; nothing to do.")
        return []
    db.set_status(conn, vid, "pending")
    return [vid]


def char_error_rate(ref: str, hyp: str) -> float:
    ref, hyp = ref.strip(), hyp.strip()
    prev = list(range(len(hyp) + 1))
    for i, rc in enumerate(ref, 1):
        cur = [i]
        for j, hc in enumerate(hyp, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rc != hc)))
        prev = cur
    return prev[-1] / max(1, len(ref))


CARD_EXPECTED = "التلفون ديالي طاح وتهرس ليه l'écran"


def validate(cfg, asr, vad_model):
    """1) model card sample, 2) synthetic file with known speech offsets, 3) speed and memory."""
    models = cfg.model_path.parent
    sample, ref = models / "sample.wav", (models / "sample.txt").read_text(encoding="utf-8").strip()
    out = asr.transcribe(sample.read_bytes(), vad.wav_duration(sample))
    # The card's own expected output differs from the human reference only in script choices,
    # so take the closer of the two; "silently wrong words" from a bad build would miss both.
    cer = min(char_error_rate(ref, out["text"]), char_error_rate(CARD_EXPECTED, out["text"]))
    print(f"[1] sample.wav\n    reference: {ref}\n    card:      {CARD_EXPECTED}\n    model:     {out['text']}\n"
          f"    language={out['language']} CER vs closest={cer:.1%}")

    # [2] place the sample at known offsets with silence in between; VAD must recover the shifts exactly
    probs = vad_model.probabilities(sample)
    own = vad.speech_regions(probs, total_s=vad.wav_duration(sample))
    with wave.open(str(sample), "rb") as w:
        clip = w.readframes(w.getnframes())
    offsets, gaps = [], [2.0, 4.0, 1.5]
    synth = cfg.data_dir / "validate_synthetic.wav"
    with wave.open(str(synth), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        t = 0.0
        for g in gaps[:2]:
            w.writeframes(b"\0\0" * int(g * 16000))
            t += g
            offsets.append(t)
            w.writeframes(clip)
            t += len(clip) / 32000
        w.writeframes(b"\0\0" * int(gaps[2] * 16000))
    p2 = vad_model.probabilities(synth)
    found = vad.segment(p2, vad.speech_regions(p2, total_s=vad.wav_duration(synth)), max_s=cfg.max_segment_s)
    expected = [(round(o + own[0][0], 2), round(o + own[-1][1], 2)) for o in offsets]
    err = (max(abs(x - y) for f, e in zip(found, expected) for x, y in zip(f, e))
           if len(found) == len(expected) else None)
    print(f"[2] synthetic file, speech inserted at {offsets} s\n    expected segments {expected}\n    VAD segments      "
          f"{[(round(a, 2), round(b, 2)) for a, b in found]}\n    max boundary error: "
          f"{'%.3f s' % err if err is not None else 'segment count mismatch'}")
    t0 = time.time()
    texts = [asr.transcribe(vad.wav_slice(synth, a, b), b - a)["text"] for a, b in found]
    el = time.time() - t0
    speech = sum(b - a for a, b in found)
    print(f"    segment texts: {texts}")
    print(f"[3] {speech:.1f} s of speech in {el:.1f} s -> RTF {el / speech:.2f} (single stream, {cfg.threads} threads)")
    if cfg.slots > 1:  # throughput with every slot busy: what a real run gets
        data, dur, n = sample.read_bytes(), vad.wav_duration(sample), cfg.slots
        t0 = time.time()
        with ThreadPoolExecutor(n) as pool:
            outs = list(pool.map(lambda _: asr.transcribe(data, dur), range(n)))
        el_n = time.time() - t0
        same = sum(o["text"] == out["text"] for o in outs)
        print(f"[4] {n} concurrent requests: {n * dur:.0f} s of audio in {el_n:.1f} s -> {n * dur / el_n:.1f}x realtime; "
              f"{same}/{n} texts identical to the single request")
    try:
        with open(f"/proc/{asr.proc.pid}/status") as f:
            hwm = next(line for line in f if line.startswith("VmHWM"))
        print(f"    {asr.name} peak memory: {hwm.split(':')[1].strip()}")
    except (OSError, AttributeError, StopIteration):
        print(f"    {asr.name} peak memory: not measurable on this OS (read VmHWM on Linux)")
    ok = err is not None and err < 0.25 and cer <= 0.25 and out["language"] == "Darija"
    synth.unlink(missing_ok=True)
    return ok, el / speech


def main(argv=None):
    pipeline.stdout_utf8()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--channel", help="channel URL, @handle or UC... id")
    p.add_argument("--list", action="store_true", help="list videos without transcribing")
    p.add_argument("--video", help="process one video (URL or id)")
    p.add_argument("--resume", action="store_true", help="process everything pending, all channels")
    p.add_argument("--retry-failed", action="store_true")
    p.add_argument("--update", action="store_true", help="re-scan channels for new videos, then process")
    p.add_argument("--export", action="store_true")
    p.add_argument("--search")
    p.add_argument("--correct", nargs=2, metavar=("SEGMENT_ID", "TEXT"), help="store a corrected text (raw is kept)")
    p.add_argument("--validate", action="store_true")
    p.add_argument("--windows", metavar="WORDLIST", help="cut context windows around segments matching a word list "
                   "(e.g. lexicons/football.txt) into exports/windows/")
    p.add_argument("--tally", metavar="WORDLIST", help="count speech time judged on-topic from "
                   "exports/windows/<name>_verdicts.csv (after --windows and the AI review)")
    p.add_argument("--tiers", default="strong,insult,context", help="word-list tiers that open a window (with --windows)")
    p.add_argument("--context-s", type=float, metavar="S", help="with --windows: keep S seconds before and after "
                   "each hit (default: one segment each side)")
    p.add_argument("--only", metavar="FILE", help="with --windows/--tally: only the video ids listed in FILE "
                   "(one per line)")
    p.add_argument("--limit", type=int, help="process at most N videos this run")
    p.add_argument("--prepare", action="store_true", help="download + VAD all pending videos and keep their audio "
                   "as FLAC in local_audio, so a GPU machine can transcribe them without contacting YouTube")
    p.add_argument("--snapshot", metavar="FILE", help="write a consistent copy of the database to FILE")
    p.add_argument("--serve", action="store_true", help="start the ASR server and keep the model loaded; later "
                   "runs (and restarts after a crash) reuse it instead of loading the model again")
    a = p.parse_args(argv)
    # `timeout`/`kill` send SIGTERM; stop as cleanly as Ctrl+C (a background job ignores SIGINT)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    if not any([a.channel, a.video, a.resume, a.retry_failed, a.update, a.export, a.search, a.correct, a.validate,
                a.windows, a.tally, a.prepare, a.snapshot, a.serve]):
        p.error("nothing to do; see --help")

    cfg = Config.from_env()
    if cfg.offline and (a.channel or a.update or a.video or a.prepare):
        p.error("DTE_OFFLINE=1: this machine must not contact YouTube; use --resume")
    conn = db.connect(cfg.db_path)

    if a.snapshot:
        dst = Path(a.snapshot)
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".part")
        tmp.unlink(missing_ok=True)
        out = sqlite3.connect(tmp)
        conn.backup(out)  # SQLite online backup: a consistent copy even while another process writes
        ok = out.execute("PRAGMA integrity_check").fetchone()[0]
        done = out.execute("SELECT COUNT(*) FROM transcript_segments WHERE text IS NOT NULL").fetchone()[0]
        out.close()
        if ok != "ok":
            sys.exit(f"snapshot failed integrity_check: {ok}")
        os.replace(tmp, dst)  # atomic: a copy in progress never shows up under the final name
        print(f"snapshot {dst}: integrity ok, {done} transcribed segments")
        return 0
    if a.serve:
        from dte.asr import make_asr
        asr = make_asr(cfg).start()
        print(f"serving {asr.version} at {asr.url}", flush=True)
        try:
            while asr.proc and asr.proc.poll() is None:
                time.sleep(5)
        finally:
            asr.stop()
        return 1  # the server exited (or one was already running)

    if a.search:
        for r in db.search(conn, a.search):
            print(f"{r['url']}&t={int(r['start_seconds'])}s  [{export.srt_time(r['start_seconds'])[:8]}]  {r['text']}")
        return 0
    if a.correct:
        with conn:
            conn.execute("INSERT INTO segment_corrections(segment_id, text) VALUES (?,?)", (int(a.correct[0]), a.correct[1]))
        print("correction stored; raw text unchanged")
        return 0
    only = set(Path(a.only).read_text(encoding="utf-8").split()) if a.only else None
    if a.windows:
        from dte import topics
        tiers = tuple(t.strip() for t in a.tiers.split(",") if t.strip())
        if bad := set(tiers) - set(topics.TIERS):
            p.error(f"unknown tier(s) {sorted(bad)}; choose from {topics.TIERS}")
        print(topics.write_windows(conn, Path(a.windows), cfg.export_dir / "windows", tiers,
                                   context_s=a.context_s, only=only))
        return 0
    if a.tally:
        from dte import topics
        try:
            s = topics.tally(conn, Path(a.tally), cfg.export_dir / "windows", only=only)
        except (FileNotFoundError, ValueError) as e:
            sys.exit(f"tally: {e}")
        print(s)
        if n := s["unjudged"]:
            print(f"NOTE: {n} window(s) have no verdict yet; the share is incomplete.")
        return 0
    if a.export:
        print(export.export_all(conn, cfg.export_dir))
        return 0

    lock = acquire_lock(cfg.data_dir / "run.lock")  # noqa: F841
    if n := pipeline.reset_interrupted(conn):
        print(f"Resuming {n} interrupted video(s).")
    if missing := youtube.check_tools(cfg.ffmpeg):
        sys.exit(f"missing tools: {missing} (run install.sh)")

    queue, channel_id = [], None
    try:
        if a.channel:
            channel_id = discover(conn, cfg, a.channel, show=a.list)
            if a.list:
                return 0
        if a.update and not a.channel:
            for (url,) in conn.execute("SELECT channel_url FROM channels WHERE tracked=1").fetchall():
                try:
                    discover(conn, cfg, url)
                except youtube.Blocked:
                    raise
                except Exception as e:  # noqa: BLE001 - one dead channel must not stop the others
                    print(f"WARNING: could not scan {url}: {e}")
    except youtube.Blocked as e:
        print(f"STOPPED: YouTube is blocking this machine ({e}). Try again later.")
        return 2
    if a.retry_failed:
        with conn:
            n = conn.execute("UPDATE videos SET processing_status='pending' WHERE processing_status='failed'").rowcount
        print(f"{n} failed video(s) re-queued")
    if a.video:
        queue = add_single_video(conn, cfg, a.video)
    elif not a.validate:
        queue = pending_ids(conn, channel_id if a.channel and not (a.resume or a.update) else None)
    if cfg.offline or a.prepare:
        have = [v for v in queue if pipeline.has_local_audio(cfg, v)]
        if cfg.offline:
            if len(have) < len(queue):
                print(f"Offline: skipping {len(queue) - len(have)} pending video(s) with no audio in {cfg.local_audio_dir}")
            queue = have
        else:
            queue = [v for v in queue if v not in set(have)]  # already prepared
    if a.limit:
        queue = queue[: a.limit]

    from dte.asr import make_asr
    vad_model = vad.SileroVAD(cfg.vad_model)
    if a.prepare:
        print(f"Preparing {len(queue)} video(s), {cfg.prepare_workers} at a time -> {cfg.local_audio_dir}")
        try:
            with ThreadPoolExecutor(cfg.prepare_workers) as pool:
                for i, (vid, msg) in enumerate(zip(queue, pool.map(
                        lambda v: pipeline.prepare_video(cfg, v, vad_model), queue)), 1):
                    print(f"[{i}/{len(queue)}] {vid}: {msg}", flush=True)
        except pipeline.StopRun as e:
            print(f"STOPPED: {e}")
            return 2
        return 0
    if not queue and not a.validate:
        print("Nothing pending.")
        print(export.export_all(conn, cfg.export_dir))
        return 0
    asr = make_asr(cfg).start()
    print(f"ASR ready: {asr.version} ({cfg.backend}), {cfg.slots} requests in flight, "
          f"{cfg.video_workers} video(s) at a time, {cfg.threads} CPU threads")
    try:
        if a.validate:
            ok, _ = validate(cfg, asr, vad_model)
            print("VALIDATION", "PASSED" if ok else "FAILED")
            return 0 if ok else 1
        counts = pipeline.run_queue(conn, cfg, queue, asr, vad_model)
        print("Run finished:", counts)
    except pipeline.StopRun as e:
        print(f"STOPPED: {e}")
        return 2
    finally:
        asr.stop()
        print(export.export_all(conn, cfg.export_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
