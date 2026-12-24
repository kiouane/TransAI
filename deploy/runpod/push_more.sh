#!/usr/bin/env bash
# Send the audio of another local folder to a pod that is already set up (push.sh may still be running).
#   bash deploy/runpod/push_more.sh HOST PORT DIR        e.g. DIR=data/local_audio_2
# Adds this machine's videos to the pod database (copy_videos.py), sends DIR/*.flac the pod lacks, and
# checks again every 30 s while --prepare is still writing into DIR. Rerun after a dropped connection.
set -euo pipefail
cd "$(dirname "$0")/../.."
HOST=${1:?HOST}; PORT=${2:?PORT}; DIR=${3:?DIR}
APP=/workspace/transAI
SSH=(ssh -p "$PORT" -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 "root@$HOST")
PY=.venv/bin/python; [ -x "$PY" ] || PY=.venv/Scripts/python

"$PY" deploy/runpod/copy_videos.py "$HOST" "$PORT"   # the pod only transcribes videos its database lists
while :; do
    "${SSH[@]}" "cd $APP/data/local_audio && for f in *.flac; do [ -e \"\$f\" ] && echo \"\$f \$(wc -c < \"\$f\")\"; done; true" \
        > "$DIR/.pod_sizes"
    preparing=$(find "$DIR" -maxdepth 1 -name '_part_*' | wc -l)   # --prepare still writing a file
    sent=0
    for f in "$DIR"/*.flac; do
        [ -e "$f" ] || continue
        name=$(basename "$f"); size=$(wc -c < "$f" | tr -d ' ')
        grep -qxe"$name $size" "$DIR/.pod_sizes" && continue
        # own temp prefix: never collides with a push.sh running at the same time
        part="$APP/data/local_audio/_part2_$name"
        "${SSH[@]}" "cat > $part && [ \$(wc -c < $part) -eq $size ] && mv $part $APP/data/local_audio/$name" < "$f" \
            || { echo "upload of $name failed; rerun the same command to continue"; exit 1; }
        sent=$((sent + 1)); echo "$(date +%H:%M:%S) $name sent"
    done
    [ "$sent" -eq 0 ] && [ "$preparing" -eq 0 ] && break
    [ "$sent" -eq 0 ] && sleep 30
done
rm -f "$DIR/.pod_sizes"
# push.sh may have finished first and let run.sh stop: restart it so the files sent here are transcribed
"${SSH[@]}" "cd $APP && touch data/.upload_done && if [ -f data/.run_done ]; then rm data/.run_done; nohup bash deploy/runpod/run.sh \$(( \$(date +%s) + 5400 )) > data/run2.log 2>&1 < /dev/null & fi"
echo "== $DIR sent. Check the pod with: /root/venv/bin/python /workspace/status.py"
