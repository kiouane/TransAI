#!/usr/bin/env bash
# Runs ON THE GPU POD. Transcribes until everything is done or END_EPOCH, restarting after crashes.
# Starts on the audio already uploaded and picks up new files as push.sh delivers them.
#   bash deploy/runpod/run.sh END_EPOCH        (push.sh computes it from the minutes you give it)
# Each segment is committed as soon as it is transcribed, so a crash or the deadline loses at most
# the requests in flight; the next run continues from the empty rows.
set -uo pipefail
cd "$(dirname "$0")/../.."
PY=/root/venv/bin/python
end=${1:?END_EPOCH}

clean=0
while :; do
    left=$(( end - $(date +%s) ))
    [ "$left" -le 60 ] && { echo "deadline reached"; break; }
    uploaded=0; [ -f data/.upload_done ] && uploaded=1   # read before the run: then that run saw every file
    # --retry-failed = re-queue failed videos, then process every pending video whose audio has arrived
    timeout -s TERM -k 120 "$left" $PY main.py --retry-failed; rc=$?
    [ "$rc" -eq 124 ] && { echo "deadline reached"; break; }
    if [ "$rc" -ne 0 ]; then
        echo "$(date -u +%H:%M:%S) run exited with $rc; restarting in 10 s"
        sleep 10
    elif [ "$uploaded" -eq 0 ]; then
        sleep 20                       # audio still arriving: pick up the next files
    else
        clean=$((clean + 1))
        [ "$clean" -ge 2 ] && break    # a second clean pass means only stubborn failures are left
    fi
done
$PY main.py --snapshot data/snapshot.sqlite
touch data/.run_done
echo "$(date -u +%H:%M:%S) finished. Pull the results now: bash deploy/runpod/pull.sh HOST PORT --install"
