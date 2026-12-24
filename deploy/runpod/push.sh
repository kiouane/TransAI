#!/usr/bin/env bash
# Run on the machine that holds the database and the prepared audio (VM: Linux; laptop: Git Bash).
#   bash deploy/runpod/push.sh HOST PORT MINUTES
# HOST/PORT: the pod's "SSH over exposed TCP" address (RunPod > Connect). MINUTES: how long the pod
# may transcribe, counted from now; leave ~15 min of the rental for pulling the results back.
# First push: code + database (seconds), pod setup starts in the background, then the audio is sent
# file by file. The pod transcribes each file as soon as it has arrived complete.
# Rerun the same command after a dropped connection: it only sends the audio still missing.
set -euo pipefail
cd "$(dirname "$0")/../.."
HOST=${1:?HOST}; PORT=${2:?PORT}; MINUTES=${3:?MINUTES}
APP=/workspace/transAI
SSH=(ssh -p "$PORT" -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 "root@$HOST")
PY=.venv/bin/python; [ -x "$PY" ] || PY=.venv/Scripts/python
END=$(( $(date +%s) + MINUTES * 60 ))

ls data/local_audio/*.flac >/dev/null 2>&1 || { echo "no data/local_audio/*.flac: run 'python main.py --prepare' first"; exit 1; }

if [ "$("${SSH[@]}" "test -f $APP/data/darija.sqlite && echo yes || echo no")" = no ]; then
    "$PY" main.py --snapshot data/push.sqlite       # consistent copy even if a run is writing
    echo "== code + database"
    tar cf - --exclude=__pycache__ main.py dte tests lexicons deploy requirements.txt models/silero_vad.onnx \
        | "${SSH[@]}" "mkdir -p $APP/data/local_audio && tar xf - -C $APP"
    "${SSH[@]}" "cat > $APP/data/darija.sqlite" < data/push.sqlite
    rm data/push.sqlite
    echo "== starting setup on the pod (log: $APP/data/setup.log)"
    # braces: only nohup goes to the background, so this ssh returns at once instead of waiting for setup
    "${SSH[@]}" "cd $APP && { nohup bash deploy/runpod/setup.sh $END > data/setup.log 2>&1 < /dev/null & }"
else
    echo "== the pod already has a database: sending only missing audio (code, database, setup untouched)"
fi

echo "== audio: $(du -sh data/local_audio | cut -f1) in $(ls data/local_audio/*.flac | wc -l) files"
"${SSH[@]}" "cd $APP/data/local_audio && for f in *.flac; do [ -e \"\$f\" ] && echo \"\$f \$(wc -c < \"\$f\")\"; done; true" \
    > data/.pod_audio_sizes
i=0; total=$(ls data/local_audio/*.flac | wc -l)
for f in data/local_audio/*.flac; do
    i=$((i + 1)); name=$(basename "$f"); size=$(wc -c < "$f" | tr -d ' ')
    grep -qxe"$name $size" data/.pod_audio_sizes && continue
    # sent under a name the app ignores, renamed only once complete: the pod never reads a partial file
    part="$APP/data/local_audio/_part_$name"
    "${SSH[@]}" "cat > $part && [ \$(wc -c < $part) -eq $size ] && mv $part $APP/data/local_audio/$name" < "$f" \
        || { echo "upload of $name failed; rerun the same command to continue"; exit 1; }
    echo "[$i/$total] $name sent"
done
"${SSH[@]}" "touch $APP/data/.upload_done"
rm -f data/.pod_audio_sizes
echo "== upload complete. Follow the pod with:"
echo "   ${SSH[*]} tail -f $APP/data/setup.log $APP/data/run.log"
echo "   bash deploy/runpod/pull.sh $HOST $PORT --every 600     # keep a fresh copy here while it runs"
