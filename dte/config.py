"""Settings from environment variables (and an optional .env file). No secrets live in code."""
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Minimal KEY=VALUE loader; real environment variables win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _ram_gb() -> float:
    try:  # Linux
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except (ValueError, AttributeError, OSError):
        return 8.0  # shortcut: unknown on Windows dev boxes, assume a laptop


def auto_slots() -> int:
    """Parallel llama-server slots: ~4 cores and ~1 GB RAM per slot on top of the ~2.6 GB base."""
    cores = os.cpu_count() or 1
    return max(1, min(16, cores // 4, int((_ram_gb() - 3) // 1)))


def gpu_vram_gb() -> float:
    """Largest NVIDIA GPU's memory, 0 if none (nvidia-smi missing or failing)."""
    if not shutil.which("nvidia-smi"):
        return 0.0
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=20, check=True).stdout
        return max(float(x) for x in out.split()) / 1024
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def detect_backend() -> str:
    """vllm (BF16 on GPU) when a GPU with enough memory and qwen-asr-serve are present, else llama (GGUF on CPU)."""
    # model card: BF16 needs ~8 GB VRAM; keep headroom for the KV cache
    return "vllm" if shutil.which("qwen-asr-serve") and gpu_vram_gb() >= 10 else "llama"


@dataclass
class Config:
    data_dir: Path
    db_path: Path
    export_dir: Path
    audio_cache: Path
    local_audio_dir: Path
    model_path: Path
    mmproj_path: Path
    vad_model: Path
    llama_server_bin: str
    server_url: str          # external llama-server; empty = start our own
    port: int
    slots: int
    threads: int
    ffmpeg: str
    js_runtimes: str
    model_version: str
    max_segment_s: float
    max_consecutive_download_failures: int
    backend: str             # llama (GGUF, CPU) or vllm (BF16, GPU)
    hf_model: str            # BF16 model for vllm: HF repo id or local folder
    vllm_serve_bin: str
    gpu_memory_utilization: float
    offline: bool            # never contact YouTube: only videos with audio in local_audio_dir are processed
    video_workers: int       # videos transcribed at the same time (they share the server's slots)
    prepare_workers: int     # parallel downloads + VAD for --prepare

    @classmethod
    def from_env(cls) -> "Config":
        load_dotenv()
        e = os.environ.get
        data = Path(e("DTE_DATA_DIR", ROOT / "data"))
        models = Path(e("DTE_MODEL_DIR", ROOT / "models"))
        model = Path(e("DTE_MODEL", models / "fihria-asr-1.7b-Q4_K_M.gguf"))
        backend = e("DTE_BACKEND", "auto")
        backend = detect_backend() if backend == "auto" else backend
        if backend not in ("llama", "vllm"):
            raise ValueError(f"DTE_BACKEND must be auto, llama or vllm, not {backend!r}")
        quant = "BF16" if backend == "vllm" else model.stem.rsplit("-", 1)[-1]  # Q4_K_M or BF16
        return cls(
            data_dir=data,
            db_path=Path(e("DTE_DB", data / "darija.sqlite")),
            export_dir=Path(e("DTE_EXPORT_DIR", data / "exports")),
            audio_cache=data / "audio_cache",
            local_audio_dir=Path(e("DTE_LOCAL_AUDIO_DIR", data / "local_audio")),
            model_path=model,
            mmproj_path=Path(e("DTE_MMPROJ", models / "mmproj-fihria-asr-1.7b-BF16.gguf")),
            vad_model=Path(e("DTE_VAD_MODEL", models / "silero_vad.onnx")),
            llama_server_bin=e("DTE_LLAMA_SERVER", "llama-server"),
            server_url=e("DTE_SERVER_URL", ""),
            port=int(e("DTE_PORT", "8089")),
            # vllm batches concurrent requests on the GPU, so many in flight keep it busy
            slots=int(e("DTE_SLOTS", "0")) or (128 if backend == "vllm" else auto_slots()),
            threads=int(e("DTE_THREADS", "0")) or (os.cpu_count() or 1),
            ffmpeg=e("DTE_FFMPEG", "ffmpeg"),
            js_runtimes=e("DTE_JS_RUNTIMES", "deno"),
            model_version=f"fihrIA-ASR-1.7B-{quant}",
            max_segment_s=float(e("DTE_MAX_SEGMENT_S", "25")),
            max_consecutive_download_failures=int(e("DTE_MAX_DOWNLOAD_FAILURES", "5")),
            backend=backend,
            hf_model=e("DTE_HF_MODEL", "fihriaLab/fihrIA-ASR-1.7B"),
            vllm_serve_bin=e("DTE_VLLM_SERVE", "qwen-asr-serve"),
            gpu_memory_utilization=float(e("DTE_GPU_MEMORY_UTILIZATION", "0.85")),
            offline=e("DTE_OFFLINE", "0") == "1",
            video_workers=int(e("DTE_VIDEO_WORKERS", "0")) or (6 if backend == "vllm" else 1),
            # VAD is one core per video; more than ~3 parallel downloads invites YouTube throttling
            prepare_workers=int(e("DTE_PREPARE_WORKERS", "0")) or max(1, min(3, (os.cpu_count() or 2) - 1)),
        )
