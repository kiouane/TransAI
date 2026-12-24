#!/usr/bin/env bash
# Install the Darija Transcript Engine on Ubuntu/Debian (CPU only). Safe to re-run.
set -euo pipefail
cd "$(dirname "$0")"

LLAMA_BUILD="${LLAMA_BUILD:-b13628}"   # tested build; the model card requires >= b9199
QUANT="${QUANT:-Q4_K_M}"               # Q4_K_M (published eval config) or BF16
HF="https://huggingface.co/fihriaLab/fihrIA-ASR-1.7B-GGUF/resolve/main"

echo "== Hardware"
echo "OS: $(. /etc/os-release && echo "$PRETTY_NAME")  CPU cores: $(nproc)  RAM: $(free -g | awk '/Mem/{print $2}') GB"
df -h . | tail -1 | awk '{print "Disk free here: "$4}'
command -v nvidia-smi >/dev/null && nvidia-smi --query-gpu=name,memory.total --format=csv || echo "GPU: none (CPU path: GGUF + llama.cpp)"

echo "== System packages"
if ! command -v ffmpeg >/dev/null || ! command -v curl >/dev/null || ! command -v unzip >/dev/null \
   || ! python3 -c "import venv, ensurepip" 2>/dev/null \
   || ! ldconfig -p | grep -q libgomp.so.1; then
  sudo apt-get update && sudo apt-get install -y ffmpeg python3-venv python3-pip curl unzip ca-certificates libgomp1
fi

python3 -c "import sys; assert sys.version_info >= (3, 10), 'Python 3.10+ required'"

echo "== Python venv"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

echo "== deno (JS runtime yt-dlp needs for YouTube)"
# Inside the project, so the systemd service user can run it too.
[ -x bin/deno/bin/deno ] || curl -fsSL https://deno.land/install.sh | DENO_INSTALL="$PWD/bin/deno" sh -s -- -y --no-modify-path

echo "== llama.cpp $LLAMA_BUILD"
if [ ! -x bin/llama/llama-server ]; then
  mkdir -p bin/llama
  curl -fsSL "https://github.com/ggml-org/llama.cpp/releases/download/$LLAMA_BUILD/llama-$LLAMA_BUILD-bin-ubuntu-x64.tar.gz" \
    | tar xz -C bin/llama --strip-components=1
fi
bin/llama/llama-server --version 2>&1 | grep -i version

echo "== Models"
mkdir -p models data
for f in "fihria-asr-1.7b-$QUANT.gguf" mmproj-fihria-asr-1.7b-BF16.gguf sample.wav; do
  # .part + mv: an interrupted download is never mistaken for a complete file on re-run
  [ -s "models/$f" ] || { curl -fL --retry 3 -o "models/$f.part" "$HF/$f" && mv "models/$f.part" "models/$f"; }
done
[ -s models/sample.txt ] || curl -fsSL -o models/sample.txt https://huggingface.co/fihriaLab/fihrIA-ASR-1.7B/resolve/main/sample.txt
[ -s models/silero_vad.onnx ] || curl -fsSL -o models/silero_vad.onnx \
  https://raw.githubusercontent.com/snakers4/silero-vad/v6.3/src/silero_vad/data/silero_vad.onnx

if [ ! -f .env ]; then
  cp .env.example .env
  cat >> .env <<EOF
DTE_LLAMA_SERVER=$PWD/bin/llama/llama-server
DTE_MODEL=$PWD/models/fihria-asr-1.7b-$QUANT.gguf
DTE_JS_RUNTIMES=deno:$PWD/bin/deno/bin/deno
EOF
fi

echo "== Tests + model validation"
.venv/bin/python -m pytest -q
.venv/bin/python main.py --validate
echo "Done. Next: .venv/bin/python main.py --channel \"https://www.youtube.com/@CHANNEL\" --list"
