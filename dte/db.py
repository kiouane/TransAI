"""SQLite storage: schema, full-text search, and the small set of queries the pipeline needs."""
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS channels (
    channel_id   TEXT PRIMARY KEY,
    channel_name TEXT,
    channel_url  TEXT,
    tracked      INTEGER NOT NULL DEFAULT 0,  -- 1 = added with --channel, re-scanned by --update
    added_at     TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS videos (
    video_id          TEXT PRIMARY KEY,
    channel_id        TEXT REFERENCES channels(channel_id),
    title             TEXT,
    url               TEXT,
    publication_date  TEXT,
    duration_seconds  REAL,
    kind              TEXT,             -- video | short | stream
    live_status       TEXT,
    processing_status TEXT NOT NULL DEFAULT 'pending',
    discovered_at     TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_videos_channel ON videos(channel_id);
CREATE INDEX IF NOT EXISTS idx_videos_status ON videos(processing_status);

-- Raw model output. text IS NULL = segment found by VAD but not transcribed yet (resume point).
CREATE TABLE IF NOT EXISTS transcript_segments (
    segment_id       INTEGER PRIMARY KEY,
    video_id         TEXT NOT NULL REFERENCES videos(video_id) ON DELETE CASCADE,
    start_seconds    REAL NOT NULL,
    end_seconds      REAL NOT NULL,
    text             TEXT,
    language         TEXT,
    model_version    TEXT,
    timestamp_method TEXT,
    review_status    TEXT,              -- raw | uncertain
    flags            TEXT,
    UNIQUE (video_id, start_seconds)
);
CREATE INDEX IF NOT EXISTS idx_segments_video ON transcript_segments(video_id);

-- Raw text is never overwritten; human corrections live here.
CREATE TABLE IF NOT EXISTS segment_corrections (
    correction_id INTEGER PRIMARY KEY,
    segment_id    INTEGER NOT NULL REFERENCES transcript_segments(segment_id) ON DELETE CASCADE,
    text          TEXT NOT NULL,
    created_at    TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_corrections_segment ON segment_corrections(segment_id);

CREATE TABLE IF NOT EXISTS processing_logs (
    log_id              INTEGER PRIMARY KEY,
    video_id            TEXT NOT NULL,
    status              TEXT NOT NULL,
    error_message       TEXT,
    processing_duration REAL,
    attempt_number      INTEGER NOT NULL,
    created_at          TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_logs_video ON processing_logs(video_id);

-- trigram: matches inside Arabic words, so prefixes like ال / و do not block a search.
CREATE VIRTUAL TABLE IF NOT EXISTS transcript_fts USING fts5(
    text, content='transcript_segments', content_rowid='segment_id', tokenize='trigram'
);
CREATE TRIGGER IF NOT EXISTS seg_fts_ins AFTER INSERT ON transcript_segments WHEN NEW.text IS NOT NULL BEGIN
    INSERT INTO transcript_fts(rowid, text) VALUES (NEW.segment_id, NEW.text);
END;
CREATE TRIGGER IF NOT EXISTS seg_fts_upd AFTER UPDATE OF text ON transcript_segments BEGIN
    INSERT INTO transcript_fts(rowid, text) VALUES (NEW.segment_id, NEW.text);
END;
CREATE TRIGGER IF NOT EXISTS seg_fts_del AFTER DELETE ON transcript_segments WHEN OLD.text IS NOT NULL BEGIN
    INSERT INTO transcript_fts(transcript_fts, rowid, text) VALUES ('delete', OLD.segment_id, OLD.text);
END;
CREATE TRIGGER IF NOT EXISTS seg_raw_immutable BEFORE UPDATE OF text ON transcript_segments
WHEN OLD.text IS NOT NULL BEGIN
    SELECT RAISE(ABORT, 'raw transcript is immutable; add a row to segment_corrections');
END;
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    return conn


def upsert_channel(conn, channel_id, channel_name, channel_url, tracked=False):
    with conn:
        conn.execute(
            "INSERT INTO channels(channel_id, channel_name, channel_url, tracked) VALUES (?,?,?,?) "
            "ON CONFLICT(channel_id) DO UPDATE SET channel_name=excluded.channel_name, "
            "channel_url=excluded.channel_url, tracked=MAX(tracked, excluded.tracked)",
            (channel_id, channel_name, channel_url, int(tracked)),
        )


def add_videos(conn, channel_id, videos) -> int:
    """Insert unseen videos; returns how many were new. Known ids only get live_status refreshed,
    so a livestream that has since been archived becomes processable."""
    with conn:
        known = {r[0] for r in conn.execute("SELECT video_id FROM videos WHERE channel_id=?", (channel_id,))}
        conn.executemany(
            "INSERT INTO videos(video_id, channel_id, title, url, duration_seconds, kind, live_status, publication_date) "
            "VALUES (:video_id, :channel_id, :title, :url, :duration_seconds, :kind, :live_status, :publication_date) "
            "ON CONFLICT(video_id) DO UPDATE SET live_status=excluded.live_status, "
            "duration_seconds=COALESCE(videos.duration_seconds, excluded.duration_seconds)",
            [{**v, "channel_id": channel_id} for v in videos],
        )
        return sum(v["video_id"] not in known for v in videos)


def set_status(conn, video_id, status):
    with conn:
        conn.execute("UPDATE videos SET processing_status=? WHERE video_id=?", (status, video_id))


def log(conn, video_id, status, error=None, duration=None, attempt=1):
    with conn:
        conn.execute(
            "INSERT INTO processing_logs(video_id, status, error_message, processing_duration, attempt_number) VALUES (?,?,?,?,?)",
            (video_id, status, error, duration, attempt),
        )


def next_attempt(conn, video_id) -> int:
    row = conn.execute("SELECT COUNT(*) FROM processing_logs WHERE video_id=? AND status='started'", (video_id,)).fetchone()
    return row[0] + 1


def search(conn, query: str, limit: int = 20):
    sql = ("SELECT s.segment_id, s.video_id, v.url, s.start_seconds, s.end_seconds, s.text "
           "FROM transcript_segments s JOIN videos v USING(video_id) ")
    if len(query) < 3:  # trigram index needs >= 3 chars
        return conn.execute(sql + "WHERE s.text LIKE ? LIMIT ?", (f"%{query}%", limit)).fetchall()
    phrase = '"' + query.replace('"', '""') + '"'  # quote so user input is a literal phrase, not FTS syntax
    return conn.execute(
        sql + "JOIN transcript_fts f ON f.rowid = s.segment_id WHERE transcript_fts MATCH ? ORDER BY rank LIMIT ?",
        (phrase, limit),
    ).fetchall()
