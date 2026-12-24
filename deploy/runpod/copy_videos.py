"""Add the channels and videos this machine's database lists to the pod's database.
The pod never contacts YouTube, so it only transcribes videos its own database knows. Rows the pod
already has (status, transcripts) are never changed: INSERT OR IGNORE only adds missing ones.
    python deploy/runpod/copy_videos.py HOST PORT"""
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

LOAD = r'''
import json, sqlite3
d = json.loads(DATA)
c = sqlite3.connect(TARGET, timeout=60)  # the pod's run may be writing: wait for it
with c:
    c.executemany("INSERT OR IGNORE INTO channels(channel_id, channel_name, channel_url, tracked) VALUES (?,?,?,?)",
                  d["channels"])
    n = c.executemany("INSERT OR IGNORE INTO videos(video_id, channel_id, title, url, publication_date, "
                      "duration_seconds, kind, live_status) VALUES (?,?,?,?,?,?,?,?)", d["videos"]).rowcount
print(n, "new video(s) added to the pod database")
'''


def program(src_db, target="/workspace/transAI/data/darija.sqlite"):
    src = sqlite3.connect(src_db)
    d = {"channels": src.execute("SELECT channel_id, channel_name, channel_url, tracked FROM channels").fetchall(),
         "videos": src.execute("SELECT video_id, channel_id, title, url, publication_date, duration_seconds, kind, "
                               "live_status FROM videos").fetchall()}
    src.close()
    return LOAD.replace("DATA", repr(json.dumps(d))).replace("TARGET", repr(target))


if __name__ == "__main__":
    host, port = sys.argv[1:3]
    prog = program(Path(__file__).resolve().parents[2] / "data" / "darija.sqlite")
    # the program travels on stdin: no quoting through the remote shell
    subprocess.run(["ssh", "-p", port, f"root@{host}", "/root/venv/bin/python", "-"],
                   input=prog, text=True, encoding="utf-8", check=True)
