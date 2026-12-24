import base64
import shutil
import sqlite3
import wave
from pathlib import Path

import numpy as np
import pytest

from dte import asr, db, export, pipeline, vad, youtube


# ---------- parsing ----------

def test_parse_output_server_and_cli_formats():
    assert asr.parse_output("language Darija التلفون ديالي طاح") == ("Darija", "التلفون ديالي طاح")
    assert asr.parse_output("language Darija<asr_text>téléphone ديالي l'écran") == ("Darija", "téléphone ديالي l'écran")
    assert asr.parse_output("no prefix here") == (None, "no prefix here")
    # real outputs where the text starts with a Latin word glued to the language name
    assert asr.parse_output("language DarijaYouTube عالم خور") == ("Darija", "YouTube عالم خور")
    assert asr.parse_output("language DarijaWhat is his age today?") == ("Darija", "What is his age today?")
    assert asr.parse_output("language Darijahao piao lian") == ("Darija", "hao piao lian")


def test_channel_url_forms():
    assert youtube.channel_url("@Foo") == "https://www.youtube.com/@Foo"
    assert youtube.channel_url("UCBR8-60-B28hp2BmDPdntcQ") == "https://www.youtube.com/channel/UCBR8-60-B28hp2BmDPdntcQ"
    assert youtube.channel_url("https://www.youtube.com/@Foo/videos?x=1") == "https://www.youtube.com/@Foo"
    assert youtube.channel_url("youtube.com/@Foo/") == "https://youtube.com/@Foo"


def test_video_id_forms():
    for v in ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=3", "https://youtu.be/dQw4w9WgXcQ",
              "https://www.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"):
        assert youtube.video_id(v) == "dQw4w9WgXcQ"
    with pytest.raises(ValueError):
        youtube.video_id("not a video")


def test_error_classification():
    assert youtube.classify("Sign in to confirm you're not a bot") is youtube.Blocked
    assert youtube.classify("HTTP Error 429: Too Many Requests") is youtube.Blocked
    assert youtube.classify("Private video. Sign in if you've been granted access") is youtube.Unavailable
    assert youtube.classify("Join this channel to get access to members-only content") is youtube.Unavailable
    assert youtube.classify("Connection reset by peer") is RuntimeError


def test_srt_time():
    assert export.srt_time(0) == "00:00:00,000"
    assert export.srt_time(3723.4567) == "01:02:03,457"


# ---------- quality flags ----------

def test_quality_flags():
    assert pipeline.quality_flags("واحد جوج", 2.0, None, False) == []
    assert "empty_output" in pipeline.quality_flags("", 2.0, None, False)
    assert "repetition_loop" in pipeline.quality_flags("شكرا بزاف " * 8, 5.0, None, False)
    assert pipeline.quality_flags("لا لا لا لا لا. صافي", 3.0, None, False) == []  # real speech, not a loop
    assert "too_dense" in pipeline.quality_flags("x" * 200, 1.0, None, False)
    assert "duplicate_of_previous" in pipeline.quality_flags("نفس الجملة بالضبط", 3.0, "نفس الجملة بالضبط", False)
    assert "truncated" in pipeline.quality_flags("abc", 3.0, None, True)


# ---------- segmentation ----------

def probs_from(spans, total_s):
    step = vad.WIN / vad.SR
    p = np.zeros(int(total_s / step), dtype=np.float32)
    for a, b in spans:
        p[int(a / step):int(b / step)] = 0.9
    return p


def test_speech_regions_recover_known_spans():
    regions = vad.speech_regions(probs_from([(2, 5), (9, 12)], 15), pad_s=0, total_s=15)
    assert len(regions) == 2
    for (a, b), (c, d) in zip(regions, [(2, 5), (9, 12)]):
        assert abs(a - c) < 0.04 and abs(b - d) < 0.04


def test_segment_caps_length_merges_close_regions_no_overlap():
    probs = probs_from([(0, 70)], 70)
    probs[int(20 / 0.032)] = 0.0  # one quiet window at 20 s: the split should land there
    segs = vad.segment(probs, [(0, 70)], max_s=25)
    assert all(b - a <= 25 + 1e-6 for a, b in segs)
    assert abs(segs[0][1] - 20) < 0.05
    assert all(segs[i][1] <= segs[i + 1][0] for i in range(len(segs) - 1))
    assert segs[0][0] == 0 and segs[-1][1] == 70  # nothing dropped
    assert vad.segment(probs, [(0, 3), (3.5, 6)], max_s=25) == [(0, 6)]


# ---------- database ----------

def test_fts_arabic_trigram_and_raw_immutable(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    db.upsert_channel(conn, "UC1", "c", "u")
    db.add_videos(conn, "UC1", [{"video_id": "v1", "title": "t", "url": "u", "duration_seconds": 10,
                                 "kind": "video", "live_status": None, "publication_date": None}])
    with conn:
        conn.execute("INSERT INTO transcript_segments(video_id,start_seconds,end_seconds,text) VALUES "
                     "('v1',0,2,'التلفون ديالي طاح وتهرس l''écran')")
    assert [r["video_id"] for r in db.search(conn, "تلفون")] == ["v1"]   # matches inside "التلفون"
    assert len(db.search(conn, "écran")) == 1
    assert len(db.search(conn, 'a" OR "')) == 0                          # user input is not FTS syntax
    with pytest.raises(sqlite3.IntegrityError):
        with conn:
            conn.execute("UPDATE transcript_segments SET text='x' WHERE video_id='v1'")
    assert db.add_videos(conn, "UC1", [{"video_id": "v1", "title": "t", "url": "u", "duration_seconds": 10,
                                        "kind": "video", "live_status": None, "publication_date": None}]) == 0


# ---------- end-to-end pipeline with fake audio and fake ASR ----------

class FakeVAD:
    def probabilities(self, wav):
        return probs_from([(1, 4), (6, 9)], vad.wav_duration(wav))


class FakeASR:
    version = "fake"

    def __init__(self, fail_after=None):
        self.calls, self.fail_after = 0, fail_after

    def transcribe(self, wav_bytes, duration_s):
        self.calls += 1
        if self.fail_after is not None and self.calls > self.fail_after:
            raise KeyboardInterrupt("simulated crash")
        return {"language": "Darija", "text": f"جملة {self.calls}", "raw": "", "truncated": False}


@pytest.fixture
def env(tmp_path, monkeypatch):
    class Cfg:
        audio_cache = tmp_path / "cache"
        local_audio_dir = tmp_path / "local"
        ffmpeg = "ffmpeg"
        js_runtimes = "deno"
        max_segment_s = 25.0
        slots = 2
        max_consecutive_download_failures = 3
        db_path = tmp_path / "t.sqlite"
        video_workers = 1

    def fake_fetch(vid, cache, *a):
        if vid == "gone":
            raise youtube.Unavailable("Private video")
        if vid == "blocked":
            raise youtube.Blocked("not a bot")
        cache.mkdir(parents=True, exist_ok=True)
        wav = cache / f"{vid}.wav"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
            w.writeframes(b"\0\0" * 16000 * 10)
        return wav, {"upload_date": "20240131", "duration": 10}

    monkeypatch.setattr(youtube, "fetch_audio", fake_fetch)
    conn = db.connect(tmp_path / "t.sqlite")
    db.upsert_channel(conn, "UC1", "c", "u")
    db.add_videos(conn, "UC1", [{"video_id": v, "title": v, "url": f"https://youtu.be/{v}", "duration_seconds": 10,
                                 "kind": "video", "live_status": None, "publication_date": None}
                                for v in ("a", "gone", "b", "blocked", "c")])
    return conn, Cfg(), tmp_path


def test_pipeline_statuses_blocked_stops_and_exports(env):
    conn, cfg, tmp = env
    with pytest.raises(pipeline.StopRun):
        pipeline.run_queue(conn, cfg, ["a", "gone", "b", "blocked", "c"], FakeASR(), FakeVAD())
    st = dict(conn.execute("SELECT video_id, processing_status FROM videos").fetchall())
    assert st == {"a": "done", "gone": "unavailable", "b": "done", "blocked": "pending", "c": "pending"}
    segs = conn.execute("SELECT start_seconds, end_seconds, text, timestamp_method FROM transcript_segments "
                        "WHERE video_id='a' ORDER BY start_seconds").fetchall()
    assert len(segs) == 2 and segs[0]["timestamp_method"] == "silero_vad_segment"
    assert abs(segs[0]["start_seconds"] - 0.9) < 0.05 and abs(segs[1]["end_seconds"] - 9.1) < 0.05
    assert conn.execute("SELECT publication_date FROM videos WHERE video_id='a'").fetchone()[0] == "2024-01-31"
    res = export.export_all(conn, tmp / "out")
    assert res["videos"] == 2
    srt = (tmp / "out" / "raw" / "srt" / "a.srt").read_text(encoding="utf-8")
    assert "00:00:00,892 --> 00:00:04,100" in srt and "جملة" in srt  # 32 ms VAD grid, 0.1 s pad
    assert (tmp / "out" / "dataset.csv").read_bytes().startswith(b"\xef\xbb\xbf")


def test_crash_mid_video_resumes_without_duplicates(env):
    conn, cfg, _ = env
    cfg.slots = 1
    with pytest.raises(KeyboardInterrupt):
        pipeline.process_video(conn, cfg, "a", FakeASR(fail_after=1), FakeVAD())
    filled = conn.execute("SELECT COUNT(*) FROM transcript_segments WHERE video_id='a' AND text IS NOT NULL").fetchone()[0]
    assert filled == 1  # first segment committed before the crash
    assert pipeline.reset_interrupted(conn) == 1
    fake = FakeASR()
    assert pipeline.process_video(conn, cfg, "a", fake, FakeVAD()) == "done"
    assert fake.calls == 1  # only the missing segment was transcribed
    assert conn.execute("SELECT COUNT(*) FROM transcript_segments WHERE video_id='a'").fetchone()[0] == 2
    logs = [r[0] for r in conn.execute("SELECT attempt_number FROM processing_logs WHERE video_id='a' AND status='started'")]
    assert logs == [1, 2]


def test_js_runtime_opt():
    assert youtube.js_runtime_opt("deno") == {"deno": {}}
    assert youtube.js_runtime_opt("deno:/home/u/.deno/bin/deno") == {"deno": {"path": "/home/u/.deno/bin/deno"}}


def test_format_errors_are_retryable_and_live_is_not_yet():
    assert youtube.classify("Requested format is not available") is RuntimeError
    assert youtube.classify("This live event will begin in 3 hours") is youtube.NotYet
    assert youtube.classify("This video is not available") is youtube.Unavailable


def test_rescan_refreshes_live_status_and_only_channel_is_tracked(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    v = {"video_id": "s1", "title": "t", "url": "u", "duration_seconds": None, "kind": "stream",
         "live_status": "is_upcoming", "publication_date": None}
    db.upsert_channel(conn, "UC1", "c", "u")                 # as --video does
    assert db.add_videos(conn, "UC1", [v]) == 1
    assert db.add_videos(conn, "UC1", [{**v, "live_status": "was_live", "duration_seconds": 3600}]) == 0
    row = conn.execute("SELECT live_status, duration_seconds FROM videos WHERE video_id='s1'").fetchone()
    assert tuple(row) == ("was_live", 3600)
    assert conn.execute("SELECT tracked FROM channels").fetchone()[0] == 0
    db.upsert_channel(conn, "UC1", "c", "u", tracked=True)   # as --channel does
    db.upsert_channel(conn, "UC1", "c", "u")                 # a later --video must not untrack it
    assert conn.execute("SELECT tracked FROM channels").fetchone()[0] == 1


# ---------- topic windows ----------

def test_normalize_and_matcher_affixes(tmp_path):
    from dte import topics
    assert topics.normalize("أُمْ إِبْنِه آه، مدرسة ـــ هههههه") == "ام ابنه اه مدرسه هههههه"
    assert topics.normalize("Écran!! zzz gooool") == "ecran zzz gol"
    lex = tmp_path / "l.txt"
    lex.write_text("[strong]\nملعب، كورة، الماتش, zzz, coup d'envoi\n[context]\nبنت\n", encoding="utf-8")
    terms = topics.load_lexicon(lex)
    assert terms == {"ملعب": "strong", "كوره": "strong", "ماتش": "strong", "zzz": "strong", "coup d envoi": "strong", "بنت": "context"}
    m = topics.Matcher(terms)
    hits = lambda t: [h[0] for h in m.find(t)]  # noqa: E731
    assert hits("قال ليه لماتش والبنت ديالو") == ["ماتش", "بنت"]        # glued ل / و+ال
    assert hits("كورتها") == ["كوره"]                                    # ة written ت before an ending
    assert hits("هاد الشي zzz و Coup d’envoi") == ["zzz", "coup d envoi"]
    assert hits("X عندك") == [] and hits("ديكورات") == []                  # no partial-word hits


def test_windows_merge_neighbours_and_filter_tiers(tmp_path):
    from dte import topics
    conn = db.connect(tmp_path / "t.sqlite")
    db.upsert_channel(conn, "UC1", "c", "u")
    db.add_videos(conn, "UC1", [{"video_id": "v1", "title": "t", "url": "https://y/watch?v=v1", "duration_seconds": 99,
                                 "kind": "video", "live_status": None, "publication_date": "2026-01-01"}])
    texts = ["سلام", "شي حاجة", "ماتش", "والو", "البنت", "عادي", "عادي", "عادي", "ماتش"]
    with conn:
        conn.executemany("INSERT INTO transcript_segments(video_id,start_seconds,end_seconds,text) VALUES ('v1',?,?,?)",
                         [(10 * i, 10 * i + 9, t) for i, t in enumerate(texts)])
        conn.execute("UPDATE videos SET processing_status='done'")
    m = topics.Matcher({"ماتش": "strong", "بنت": "context"})
    wins = list(topics.find_windows(conn, m))
    # hits at 2 and 4 -> windows 1-3 and 3-5 overlap -> one window 1..5; hit at 8 -> 7..8 (end of video)
    assert [(w["start_seconds"], w["end_seconds"]) for w in wins] == [(10, 59), (70, 89)]
    assert wins[0]["link"] == "https://y/watch?v=v1&t=10s" and len(wins[0]["hit_segment_ids"]) == 2
    assert [(w["start_seconds"], w["end_seconds"]) for w in topics.find_windows(conn, m, tiers=("strong",))] \
        == [(10, 39), (70, 89)]
    # context_s=0 keeps only the hit segments themselves, so the three hits no longer merge
    assert [(w["start_seconds"], w["end_seconds"]) for w in topics.find_windows(conn, m, context_s=0)] \
        == [(20, 29), (40, 49), (80, 89)]
    assert list(topics.find_windows(conn, m, only={"other"})) == []      # only: other videos are skipped
    out = topics.write_windows(conn, _lex(tmp_path), tmp_path / "w")
    assert out["windows"] == 2 and (tmp_path / "w" / "l.txt").read_text(encoding="utf-8").count("===") == 2


def _lex(tmp_path):
    p = tmp_path / "l.txt"
    p.write_text("[strong]\nماتش\n[context]\nبنت\n", encoding="utf-8")
    return p


def test_real_lexicon_false_and_true_hits():
    from pathlib import Path
    from dte import topics
    m = topics.Matcher(topics.load_lexicon(Path(__file__).parent.parent / "lexicons" / "football.txt"))
    for ordinary in ("بهدف", "smash that like", "footing"):
        assert m.find(ordinary) == [], ordinary
    found = lambda t: [h[0] for h in m.find(t)]  # noqa: E731
    assert found("كورتو") == ["كوره"]                                    # ة written ت before an ending
    assert found("غنلعب") == ["نلعب"]                                    # future prefix غ
    assert found("Goals") == ["goal"] and found("Stade") == ["stade"]


def test_tally_counts_yes_and_unsure_and_keeps_verdicts(tmp_path):
    import csv
    from dte import topics
    conn = db.connect(tmp_path / "t.sqlite")
    db.upsert_channel(conn, "UC1", "c", "u")
    db.add_videos(conn, "UC1", [{"video_id": "v1", "title": "t", "url": "https://y/watch?v=v1", "duration_seconds": 99,
                                 "kind": "video", "live_status": None, "publication_date": "2026-01-01"}])
    texts = ["سلام", "شي حاجة", "ماتش", "والو", "عادي", "عادي", "عادي", "عادي", "ماتش", "عادي"]  # 10 s each
    with conn:
        conn.executemany("INSERT INTO transcript_segments(video_id,start_seconds,end_seconds,text) VALUES ('v1',?,?,?)",
                         [(10 * i, 10 * i + 10, t) for i, t in enumerate(texts)])
        conn.execute("UPDATE videos SET processing_status='done'")
    out = tmp_path / "w"
    topics.write_windows(conn, _lex(tmp_path), out)
    vpath = out / "l_verdicts.csv"
    rows = list(csv.DictReader(open(vpath, encoding="utf-8-sig")))
    assert [r["window_id"] for r in rows] == ["v1#1", "v1#2"] and all(r["verdict"] == "" for r in rows)
    with pytest.raises(ValueError):  # an unjudged file is fine, a bad value is not
        vpath.write_text("window_id,verdict,segment_ids,note\nv1#1,maybe,,\n", encoding="utf-8")
        topics.tally(conn, _lex(tmp_path), out)
    # window 1 = segments 2,3,4 (ids); AI says the talk covers the hit and the next segment
    vpath.write_text("window_id,verdict,segment_ids,note\nv1#1,yes,3 4,\nv1#2,unsure,,\n", encoding="utf-8")
    s = topics.tally(conn, _lex(tmp_path), out)
    assert (s["judged"], s["topic_minutes"], s["share_min"], s["share_max"]) == (2, 0.3, 0.2, 0.3)
    topics.write_windows(conn, _lex(tmp_path), out)          # re-running windows keeps the verdicts
    assert "v1#1,yes" in vpath.read_text(encoding="utf-8")


def test_parallel_videos_and_interrupt_resume(env):
    conn, cfg, _ = env
    cfg.video_workers = 3
    ids = ["a", "b", "c"]

    class StopAfter(FakeASR):  # Ctrl+C arrives after 2 segments
        def transcribe(self, wav_bytes, duration_s):
            if self.calls >= 2:
                pipeline.STOP.set()
            return super().transcribe(wav_bytes, duration_s)

    with pytest.raises(pipeline.Interrupted):
        pipeline.run_queue(conn, cfg, ids, StopAfter(), FakeVAD())
    st = dict(conn.execute("SELECT video_id, processing_status FROM videos WHERE video_id IN ('a','b','c')").fetchall())
    assert "failed" not in st.values()  # an interruption is not the video's fault
    assert pipeline.reset_interrupted(conn) >= 1
    pipeline.run_queue(conn, cfg, [v for v in ids if st[v] != "done"], FakeASR(), FakeVAD())
    rows = conn.execute("SELECT video_id, COUNT(*), COUNT(text) FROM transcript_segments GROUP BY video_id").fetchall()
    assert [tuple(r) for r in rows] == [("a", 2, 2), ("b", 2, 2), ("c", 2, 2)]  # no duplicates, nothing missing
    assert {r[0] for r in conn.execute("SELECT processing_status FROM videos WHERE video_id IN ('a','b','c')")} == {"done"}


FFMPEG = Path(__file__).resolve().parent.parent / "bin" / "ffmpeg" / "ffmpeg.exe"


@pytest.mark.skipif(not (FFMPEG.exists() or shutil.which("ffmpeg")), reason="needs ffmpeg")
def test_prepare_keeps_lossless_audio_and_segments(env, monkeypatch):
    conn, cfg, tmp = env
    cfg.ffmpeg = str(FFMPEG) if FFMPEG.exists() else "ffmpeg"
    noise = np.random.default_rng(0).integers(-3000, 3000, 16000 * 10, dtype=np.int16).tobytes()

    def fetch(vid, cache, local_dir, *a):
        cache.mkdir(parents=True, exist_ok=True)
        wav = cache / f"{vid}.wav"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
            w.writeframes(noise)
        return wav, {}

    monkeypatch.setattr(youtube, "fetch_audio", fetch)
    assert pipeline.prepare_video(cfg, "a", FakeVAD()).startswith("prepared (2")
    flac = cfg.local_audio_dir / "a.flac"
    assert flac.exists() and pipeline.has_local_audio(cfg, "a") and not (cfg.audio_cache / "a.wav").exists()
    back = youtube.to_wav(flac, tmp / "back.wav", cfg.ffmpeg)  # what the GPU machine will decode
    with wave.open(str(back), "rb") as w:
        assert w.getframerate() == 16000 and w.readframes(w.getnframes()) == noise  # bit-identical samples
    assert conn.execute("SELECT COUNT(*) FROM transcript_segments WHERE video_id='a' AND text IS NULL").fetchone()[0] == 2


def wav_seconds(b):
    import io
    with wave.open(io.BytesIO(b)) as w:
        return w.getnframes() / w.getframerate()


def make_wav(seconds):
    import io
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(b"\1\0" * int(seconds * 16000))
    return buf.getvalue()


def test_pad_wav_only_lengthens_short_clips():
    short, long_ = make_wav(0.2), make_wav(2.0)
    padded = asr.pad_wav(short)
    assert wav_seconds(padded) == 0.5 and padded[44:].startswith(short[44:])  # original samples first, then silence
    assert asr.pad_wav(long_) is long_


def test_vllm_backend_against_fake_server(tmp_path):
    import json as _json
    import threading
    import urllib.error
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from dte.asr import VllmServerASR

    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body=b""):
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self._send(200, b'{"version":"0.14.0"}' if self.path == "/version" else b"")  # vLLM /health: empty body

        def do_POST(self):
            body = _json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(body)
            wav_in = base64.b64decode(body["messages"][1]["content"][0]["input_audio"]["data"])
            assert wav_seconds(wav_in) >= 0.5  # short clips arrive padded
            if body["max_tokens"] == 48:  # a 0 s clip: pretend the server rejects it
                return self._send(400, b'{"error":"bad audio"}')
            out = {"choices": [{"message": {"content": "language Darija<asr_text>سلام labas"},
                                "finish_reason": "length" if len(seen) == 1 else "stop"}]}
            self._send(200, _json.dumps(out).encode())

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    class C:
        server_url = f"http://127.0.0.1:{srv.server_port}"
        port, slots, data_dir = srv.server_port, 4, tmp_path
        model_version = "fihrIA-ASR-1.7B-BF16"

    try:
        asr = VllmServerASR(C()).start()
        assert asr.version == "fihrIA-ASR-1.7B-BF16@vllm-0.14.0"
        clip = make_wav(0.2)
        r = asr.transcribe(clip, 10.0)
        assert r == {"language": "Darija", "text": "سلام labas", "raw": "language Darija<asr_text>سلام labas",
                     "truncated": True}
        assert seen[0]["model"] == "fihria-asr" and seen[0]["temperature"] == 0.0 and seen[0]["repetition_penalty"] == 1.0
        assert seen[0]["messages"][1]["content"][0]["type"] == "input_audio"
        assert not asr.transcribe(clip, 3.0)["truncated"]
        with pytest.raises(urllib.error.HTTPError):  # raised, not treated as a crash (no restart)
            asr.transcribe(clip, 0.0)
    finally:
        srv.shutdown()
