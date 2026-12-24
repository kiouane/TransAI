"""Dataset exports: JSONL, CSV, per-video SRT/TXT and a statistics report. All UTF-8."""
import csv
import json
from pathlib import Path

from dte.topics import normalize

UNCERTAIN_MARK = "[غير واضح / unclear]"

ROWS_SQL = """
SELECT s.segment_id, s.video_id, v.url AS video_url, v.title, v.channel_id, v.publication_date,
       s.start_seconds, s.end_seconds, s.text, s.language, s.model_version, s.timestamp_method,
       s.review_status, s.flags,
       (SELECT c.text FROM segment_corrections c WHERE c.segment_id = s.segment_id
        ORDER BY c.correction_id DESC LIMIT 1) AS corrected_text
FROM transcript_segments s JOIN videos v USING(video_id)
WHERE s.text IS NOT NULL AND v.processing_status = 'done'
ORDER BY v.publication_date, s.video_id, s.start_seconds
"""


def srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def display_text(row) -> str:
    text = row["text"].strip()
    if not text:
        return UNCERTAIN_MARK
    return f"{text} {UNCERTAIN_MARK}" if row["review_status"] == "uncertain" else text


def export_all(conn, out: Path) -> dict:
    """Raw transcripts only in raw/; corrections appear as a separate corrected_text column."""
    raw_dir = out / "raw"
    (raw_dir / "srt").mkdir(parents=True, exist_ok=True)
    (raw_dir / "txt").mkdir(parents=True, exist_ok=True)
    rows = [dict(r) for r in conn.execute(ROWS_SQL)]
    for r in rows:
        r["text_norm"] = normalize(r["text"])  # search/count form; text stays raw
    with open(out / "dataset.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(out / "dataset.csv", "w", encoding="utf-8-sig", newline="") as f:  # BOM so Excel shows Arabic
        if rows:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    by_video = {}
    for r in rows:
        by_video.setdefault(r["video_id"], []).append(r)
    for vid, segs in by_video.items():
        with open(raw_dir / "srt" / f"{vid}.srt", "w", encoding="utf-8") as f:
            for i, r in enumerate(segs, 1):
                f.write(f"{i}\n{srt_time(r['start_seconds'])} --> {srt_time(r['end_seconds'])}\n{display_text(r)}\n\n")
        with open(raw_dir / "txt" / f"{vid}.txt", "w", encoding="utf-8") as f:
            f.write(f"{segs[0]['title']}\n{segs[0]['video_url']}\n"
                    f"model: {segs[0]['model_version']} | timestamps: {segs[0]['timestamp_method']} "
                    f"(segment-level, not word-level)\n\n")
            for r in segs:
                f.write(f"[{srt_time(r['start_seconds'])[:8]} - {srt_time(r['end_seconds'])[:8]}] {display_text(r)}\n")
    stats = report(conn)
    (out / "report.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "report.md").write_text(report_markdown(stats), encoding="utf-8")
    return {"segments": len(rows), "videos": len(by_video), "dir": str(out)}


def report(conn) -> dict:
    q = lambda sql: conn.execute(sql).fetchall()
    return {
        "channels": [dict(r) for r in q("SELECT channel_id, channel_name, channel_url FROM channels")],
        "videos_by_status": {r[0]: r[1] for r in q("SELECT processing_status, COUNT(*) FROM videos GROUP BY 1")},
        "videos_by_kind": {r[0] or "unknown": r[1] for r in q("SELECT kind, COUNT(*) FROM videos GROUP BY 1")},
        "total_video_hours": round((q("SELECT SUM(duration_seconds) FROM videos")[0][0] or 0) / 3600, 2),
        "transcribed_video_hours": round((q("SELECT SUM(duration_seconds) FROM videos WHERE processing_status='done'")[0][0] or 0) / 3600, 2),
        "segments": q("SELECT COUNT(*) FROM transcript_segments WHERE text IS NOT NULL")[0][0],
        "segments_pending": q("SELECT COUNT(*) FROM transcript_segments WHERE text IS NULL")[0][0],
        "speech_hours": round((q("SELECT SUM(end_seconds-start_seconds) FROM transcript_segments WHERE text IS NOT NULL")[0][0] or 0) / 3600, 2),
        "segments_uncertain": q("SELECT COUNT(*) FROM transcript_segments WHERE review_status='uncertain'")[0][0],
        "flags": {r[0]: r[1] for r in q("SELECT flags, COUNT(*) FROM transcript_segments WHERE flags IS NOT NULL GROUP BY 1")},
        "languages": {r[0] or "none": r[1] for r in q("SELECT language, COUNT(*) FROM transcript_segments WHERE text IS NOT NULL GROUP BY 1")},
        "corrections": q("SELECT COUNT(*) FROM segment_corrections")[0][0],
        "processing_hours": round((q("SELECT SUM(processing_duration) FROM processing_logs WHERE status='done'")[0][0] or 0) / 3600, 2),
        "recent_errors": [dict(r) for r in q("SELECT video_id, status, error_message, attempt_number, created_at FROM processing_logs "
                                             "WHERE status IN ('failed','unavailable','blocked') ORDER BY log_id DESC LIMIT 20")],
    }


def report_markdown(s: dict) -> str:
    lines = ["# Darija Transcript Engine — processing report", ""]
    for k, v in s.items():
        if k == "recent_errors":
            lines += ["", "## Recent errors", ""] + [f"- `{e['video_id']}` {e['status']} (attempt {e['attempt_number']}): "
                                                    f"{(e['error_message'] or '')[:200]}" for e in v]
        else:
            lines.append(f"- **{k}**: {v}")
    return "\n".join(lines) + "\n"
