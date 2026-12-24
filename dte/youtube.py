"""Channel enumeration and audio download through yt-dlp (no API key needed).

Public, unrestricted media only: no cookies and no login, so private, members-only and
age-restricted videos are recorded as unavailable instead of being worked around.
"""
import re
import shutil
import sys
import subprocess
from pathlib import Path

import yt_dlp

TABS = {"videos": "video", "shorts": "short", "streams": "stream"}
VIDEO_ID_RE = re.compile(r"(?:v=|youtu\.be/|shorts/|live/|embed/)([\w-]{11})|^([\w-]{11})$")


class _Silent:
    """yt-dlp logger: errors raise and are logged by the pipeline; only setup warnings are shown."""
    def debug(self, msg): pass
    info = error = debug

    def warning(self, msg):
        if "javascript" in msg.lower():  # missing deno silently degrades YouTube formats: surface it
            print(msg, file=sys.stderr)


class Unavailable(Exception):
    """The video cannot be fetched without credentials or no longer exists. Do not retry."""


class NotYet(Exception):
    """Live now or upcoming: leave pending and pick it up once it is archived."""


class Blocked(Exception):
    """YouTube is throttling or bot-checking this machine. Stop the whole run."""


def js_runtime_opt(spec: str) -> dict:
    """'deno' or 'deno:/path/to/deno' -> yt-dlp's {'deno': {'path': ...}} option."""
    name, _, path = spec.partition(":")
    return {name: {"path": path} if path else {}}


def channel_url(value: str) -> str:
    """Accept a channel URL, @handle or UC... id; return the bare channel URL."""
    value = value.strip()
    if re.fullmatch(r"UC[\w-]{22}", value):
        return f"https://www.youtube.com/channel/{value}"
    if value.startswith("@"):
        return f"https://www.youtube.com/{value}"
    if not value.startswith("http"):
        value = "https://" + value
    value = value.split("?")[0].rstrip("/")
    return re.sub(r"/(videos|shorts|streams|featured|playlists|community|about)$", "", value)


def video_id(value: str) -> str:
    m = VIDEO_ID_RE.search(value.strip())
    if not m:
        raise ValueError(f"not a YouTube video id or URL: {value}")
    return m.group(1) or m.group(2)


def classify(message: str) -> type[Exception]:
    m = message.lower()
    if any(s in m for s in ("not a bot", "http error 429", "too many requests", "rate-limit", "rate limit")):
        return Blocked
    if any(s in m for s in ("premieres in", "live event will begin", "is_upcoming", "is_live")):
        return NotYet
    if "requested format" in m:  # stale yt-dlp / missing JS runtime: our problem, retryable
        return RuntimeError
    if any(s in m for s in ("private video", "video unavailable", "members-only", "join this channel",
                            "confirm your age", "age-restricted", "been removed", "copyright",
                            "this video is not available", "this video is unavailable",
                            "not available in your country")):
        return Unavailable
    return RuntimeError


def list_channel(value: str, js_runtimes: str = "deno") -> tuple[dict, list[dict], int]:
    """Return (channel, videos, duplicates). Missing tabs (no Shorts, no lives) count as empty."""
    base = channel_url(value)
    opts = {"extract_flat": "in_playlist", "quiet": True, "no_warnings": True, "skip_download": True,
            "js_runtimes": js_runtime_opt(js_runtimes), "logger": _Silent()}
    channel, videos, seen, dupes = None, [], set(), 0
    with yt_dlp.YoutubeDL(opts) as ydl:
        for tab, kind in TABS.items():
            try:
                info = ydl.extract_info(f"{base}/{tab}", download=False)
            except yt_dlp.utils.DownloadError as e:
                if "does not have a" in str(e).lower():
                    continue
                raise classify(str(e))(str(e)) from e
            channel = channel or {"channel_id": info.get("channel_id") or info["id"],
                                  "channel_name": info.get("channel") or info.get("uploader"),
                                  "channel_url": info.get("channel_url") or base}
            for e in info.get("entries") or []:
                if not e or not e.get("id"):
                    continue
                if e["id"] in seen:
                    dupes += 1
                    continue
                seen.add(e["id"])
                videos.append({"video_id": e["id"], "title": e.get("title"),
                               "url": f"https://www.youtube.com/watch?v={e['id']}",
                               "duration_seconds": e.get("duration"), "kind": kind,
                               "live_status": e.get("live_status"), "publication_date": None})
    if channel is None:
        raise RuntimeError(f"no videos, shorts or streams found for {base}")
    return channel, videos, dupes


def video_info(vid: str, js_runtimes: str = "deno") -> dict:
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "js_runtimes": js_runtime_opt(js_runtimes), "logger": _Silent()}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            return ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
    except yt_dlp.utils.DownloadError as e:
        raise classify(str(e))(str(e)) from e


def to_wav(src: Path, dst: Path, ffmpeg: str = "ffmpeg") -> Path:
    """16 kHz mono 16-bit PCM: what the model card and Silero VAD expect."""
    tmp = dst.with_suffix(".part.wav")
    subprocess.run([ffmpeg, "-nostdin", "-loglevel", "error", "-y", "-i", str(src),
                    "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(tmp)], check=True)
    tmp.replace(dst)  # atomic: a crash never leaves a half-written wav under the final name
    return dst


def fetch_audio(vid: str, cache: Path, local_dir: Path, ffmpeg: str, js_runtimes: str = "deno") -> tuple[Path, dict]:
    """Return (16 kHz wav, metadata). Uses <local_dir>/<id>.* when present, else downloads."""
    cache.mkdir(parents=True, exist_ok=True)
    wav = cache / f"{vid}.wav"
    local = next(iter(sorted(local_dir.glob(f"{vid}.*"))), None) if local_dir.is_dir() else None
    if local:
        return (wav if wav.exists() else to_wav(local, wav, ffmpeg)), {}
    opts = {"quiet": True, "no_warnings": True, "noprogress": True, "format": "bestaudio/best", "noplaylist": True,
            "outtmpl": str(cache / f"{vid}.src.%(ext)s"), "js_runtimes": js_runtime_opt(js_runtimes), "logger": _Silent(),
            "retries": 5, "fragment_retries": 5, "match_filter": yt_dlp.utils.match_filter_func("!is_live & live_status!=is_upcoming")}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=not wav.exists())
    except yt_dlp.utils.DownloadError as e:
        raise classify(str(e))(str(e)) from e
    if info.get("live_status") in ("is_live", "is_upcoming"):
        raise NotYet(f"live_status={info['live_status']}: not archived yet")
    if not wav.exists():
        src = next(iter(cache.glob(f"{vid}.src.*")), None)
        if src is None:
            raise RuntimeError("yt-dlp finished without producing an audio file")
        to_wav(src, wav, ffmpeg)
        src.unlink()
    return wav, info


def check_tools(ffmpeg: str) -> list[str]:
    return [t for t in (ffmpeg,) if not shutil.which(t)]
