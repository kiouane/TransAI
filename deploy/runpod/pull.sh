#!/usr/bin/env bash
# Run on the VM (or laptop) to bring the pod's database back.
#   bash deploy/runpod/pull.sh HOST PORT              copy it to data/from-pod.sqlite (checked)
#   bash deploy/runpod/pull.sh HOST PORT --every 600  repeat every 600 s while the pod works
#   bash deploy/runpod/pull.sh HOST PORT --install    copy, then make it this machine's database
# Do not run the app on this machine while the pod works: the pod's copy replaces this one.
set -euo pipefail
cd "$(dirname "$0")/../.."
HOST=${1:?HOST}; PORT=${2:?PORT}; MODE=${3:-}; EVERY=${4:-600}
APP=/workspace/transAI
SSH=(ssh -p "$PORT" -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 "root@$HOST")
PY=.venv/bin/python; [ -x "$PY" ] || PY=.venv/Scripts/python

pull() {
    "${SSH[@]}" "cd $APP && /root/venv/bin/python main.py --snapshot data/pull.sqlite" >/dev/null || return 1
    # set -e does not apply inside a function called with ||: every step returns on failure itself,
    # so a broken copy never replaces the last good data/from-pod.sqlite
    "${SSH[@]}" "cat $APP/data/pull.sqlite" > data/from-pod.sqlite.part || return 1
    "$PY" - data/from-pod.sqlite.part <<'EOF' || return 1
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
ok = c.execute("PRAGMA integrity_check").fetchone()[0]
if ok != "ok":
    sys.exit(f"integrity_check failed: {ok}")
status = dict(c.execute("SELECT processing_status, COUNT(*) FROM videos GROUP BY 1").fetchall())
seg = c.execute("SELECT COUNT(*), COUNT(text) FROM transcript_segments").fetchone()
models = c.execute("SELECT model_version, COUNT(*) FROM transcript_segments WHERE text IS NOT NULL GROUP BY 1").fetchall()
print(f"videos {status} | segments {seg[1]}/{seg[0]} transcribed | by model {models}")
EOF
    mv data/from-pod.sqlite.part data/from-pod.sqlite || return 1
    echo "$(date +%H:%M:%S) data/from-pod.sqlite updated"
}

if [ "$MODE" = "--every" ]; then
    while :; do pull || echo "$(date +%H:%M:%S) pull failed; keeping the previous copy"; sleep "$EVERY"; done
fi
pull || { echo "pull failed; nothing changed here"; exit 1; }
if [ "$MODE" = "--install" ]; then
    ts=$(date +%Y%m%d-%H%M%S)
    "$PY" main.py --snapshot "data/darija.before-pod-$ts.sqlite"   # keep the old one, WAL included
    # the old WAL must go with it, or SQLite would replay it into the new file
    rm -f data/darija.sqlite-wal data/darija.sqlite-shm
    mv data/from-pod.sqlite data/darija.sqlite
    echo "installed; previous database kept as data/darija.before-pod-$ts.sqlite"
    "$PY" main.py --export
fi
