#!/usr/bin/env bash
# Runs ON THE GPU POD (started by push.sh). Installs the pinned GPU stack, downloads the BF16 model,
# loads it once (--serve), validates, then starts run.sh if push.sh gave a deadline.
#   bash deploy/runpod/setup.sh [END_EPOCH]
set -euo pipefail
cd "$(dirname "$0")/../.."
APP=$PWD
VENV=/root/venv                                   # container disk: fast, thrown away with the pod
MODEL=/workspace/models/fihrIA-ASR-1.7B
PY=$VENV/bin/python
log() { echo "[$(date -u +%H:%M:%S)] $*"; }

log "GPU: $(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader | head -1)"
drv=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader | head -1 | cut -d. -f1)
# torch 2.9.1 (pinned by vllm 0.14.0, which qwen-asr 0.0.6 pins) ships CUDA 12.8 libraries
[ "$drv" -ge 570 ] || { echo "NVIDIA driver $drv is too old for CUDA 12.8; rent a pod filtered on CUDA 12.8+"; exit 1; }
command -v gcc >/dev/null || { log "installing gcc (Triton compiles kernels at runtime)"; apt-get update -qq && apt-get install -y -qq build-essential >/dev/null; }

command -v uv >/dev/null || { curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null; }
export PATH=$HOME/.local/bin:$PATH

log "downloading the BF16 model in the background -> $MODEL"
( uvx --from huggingface_hub hf download fihriaLab/fihrIA-ASR-1.7B --local-dir "$MODEL" ) > "$APP/data/model-download.log" 2>&1 &
dl=$!

log "installing the pinned GPU stack (deploy/runpod/requirements-gpu.lock.txt) into $VENV"
[ -x "$PY" ] || uv venv -q --python 3.12 "$VENV"   # uv fetches Python 3.12 itself if the image lacks it
VIRTUAL_ENV=$VENV uv pip install -q -r deploy/runpod/requirements-gpu.lock.txt
$PY -c "import torch, vllm; assert torch.cuda.is_available(), 'CUDA not visible to torch'; print('torch', torch.__version__, 'vllm', vllm.__version__, torch.cuda.get_device_name(0))"

wait $dl || { cat "$APP/data/model-download.log"; exit 1; }
cp "$MODEL/sample.wav" "$MODEL/sample.txt" models/     # --validate checks the model card's sample
FFMPEG=$($PY -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())")
cat > .env <<EOF
DTE_BACKEND=vllm
DTE_OFFLINE=1
DTE_HF_MODEL=$MODEL
DTE_VLLM_SERVE=$VENV/bin/qwen-asr-serve
DTE_FFMPEG=$FFMPEG
EOF
log "wrote .env"; cat .env

export PATH=$VENV/bin:$PATH   # vLLM / flashinfer may call tools from the venv (e.g. ninja)
$PY -m pytest -q tests

log "loading the model once (main.py --serve, log in data/vllm-server.log)"
nohup $PY main.py --serve > data/serve.log 2>&1 &
serve=$!
# wait until it answers: a --validate started earlier would launch a second server on the same GPU
until curl -sf "http://127.0.0.1:${DTE_PORT:-8089}/version" >/dev/null; do
    kill -0 $serve 2>/dev/null || { log "server failed to start:"; tail -40 data/vllm-server.log; exit 1; }
    sleep 5
done
log "model loaded"
$PY main.py --validate 2>&1 | tee data/validate-gpu.txt || true   # reuses the running server
grep -q "VALIDATION PASSED" data/validate-gpu.txt || { log "validation FAILED: not starting the run"; exit 1; }
touch data/.setup_done
log "setup done"

if [ -n "${1:-}" ]; then
    nohup bash deploy/runpod/run.sh "$1" > data/run.log 2>&1 &
    log "run.sh started; follow it with: tail -f $APP/data/run.log"
fi
