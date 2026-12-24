"""fihrIA-ASR through llama.cpp's llama-server (the model card's CPU path).

Request format and output parsing follow transcribe.py from fihriaLab/fihrIA-ASR-1.7B-GGUF.
The model is loaded once by the server and shared by every request.
"""
import base64
import io
import json
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
import wave

MIN_BUILD = 9199  # model card: older llama.cpp builds produce fluent but silently wrong words

# "language <Name>" then the transcript; llama-mtmd-cli adds <asr_text>, the server does not.
# The text can follow with no space ("language DarijaYouTube ..."), so try known names first,
# then one capitalised word; a greedy [A-Za-z]+ would swallow the first Latin word of the text.
ASR_OUTPUT_RE = re.compile(
    r"language\s+(Darija|Arabic|French|English|Spanish|[A-Z][a-z]+)\s*(?:<asr_text>)?\s*(.*)", re.DOTALL)


def parse_output(raw: str) -> tuple[str | None, str]:
    raw = raw.strip()
    m = ASR_OUTPUT_RE.search(raw)
    return (m.group(1), m.group(2).strip()) if m else (None, raw)


def max_tokens_for(duration_s: float) -> int:
    # Darija speech rarely exceeds ~6 tokens/s; generous headroom, capped at the card's 512.
    return int(min(512, 48 + 12 * duration_s))


def _http(url, body=None, timeout=600):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


class LlamaServerASR:
    def __init__(self, cfg):
        self.cfg = cfg
        self.proc = None
        self.url = cfg.server_url.rstrip("/") or f"http://127.0.0.1:{cfg.port}"
        self.build = None
        self.lock = threading.Lock()  # N worker threads may notice a dead server at once: spawn only one
        self.inflight = threading.BoundedSemaphore(cfg.slots)  # several videos share one server and one limit

    @property
    def version(self) -> str:
        return f"{self.cfg.model_version}@llama.cpp-b{self.build}"

    def _healthy(self) -> bool:
        try:
            return _http(self.url + "/health", timeout=5).get("status") == "ok"
        except (OSError, ValueError):  # ValueError: another server on the port answering a non-JSON body
            return False

    def start(self):
        with self.lock:
            return self._start()

    def _start(self):
        if self._healthy():
            pass  # external server, a server another thread just restarted, or a leftover from a killed run
        elif not self.cfg.server_url and (self.proc is None or self.proc.poll() is not None):
            log = open(self.cfg.data_dir / f"{self.name}.log", "ab")
            self.proc = subprocess.Popen(self._command(), stdout=log, stderr=subprocess.STDOUT)
        deadline = time.time() + 900
        while time.time() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                raise RuntimeError(f"{self.name} exited with {self.proc.returncode}; see data/{self.name}.log")
            if self._healthy():
                break
            time.sleep(2)
        else:
            raise TimeoutError(f"{self.name} did not become healthy in 15 minutes")
        self._check_version()
        return self

    name = "llama-server"
    extra_body = {}

    def _command(self):
        for f in (self.cfg.model_path, self.cfg.mmproj_path):
            if not f.is_file():
                raise FileNotFoundError(f"model file missing: {f} (run install.sh)")
        # Settings from the model card: f16 KV cache (default), -c 8192 per request, temp 0 per request.
        return [self.cfg.llama_server_bin, "-m", str(self.cfg.model_path), "--mmproj", str(self.cfg.mmproj_path),
                "--jinja", "--no-mmproj-offload", "-ngl", "0", "-c", str(8192 * self.cfg.slots),
                "-np", str(self.cfg.slots), "-t", str(self.cfg.threads),
                "--host", "127.0.0.1", "--port", str(self.cfg.port)]

    def _check_version(self):
        info = _http(self.url + "/props", timeout=10).get("build_info", "")
        m = re.match(r"b(\d+)", info)
        self.build = int(m.group(1)) if m else 0
        if self.build < MIN_BUILD:
            self.stop()
            raise RuntimeError(f"llama.cpp build {info!r} is older than b{MIN_BUILD}; the model card says it gives wrong words")

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(30)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    def transcribe(self, wav_bytes: bytes, duration_s: float) -> dict:
        """Returns {language, text, raw, truncated}. Restarts the server once if it died."""
        body = {
            "messages": [
                {"role": "system", "content": ""},
                {"role": "user", "content": [{"type": "input_audio", "input_audio": {
                    "data": base64.standard_b64encode(wav_bytes).decode("ascii"), "format": "wav"}}]},
            ],
            "temperature": 0.0,
            "max_tokens": max_tokens_for(duration_s),
            **self.extra_body,
        }
        for attempt in (1, 2):
            try:
                with self.inflight:
                    choice = _http(self.url + "/v1/chat/completions", body)["choices"][0]
                break
            except urllib.error.HTTPError:
                raise  # the server answered (e.g. 400 for this clip): restarting would not help
            except OSError:
                if attempt == 2 or self.cfg.server_url:
                    raise
                self.start()  # local server crashed (e.g. OOM): restart and retry once
        raw = (choice.get("message") or {}).get("content") or ""
        lang, text = parse_output(raw)
        return {"language": lang, "text": text, "raw": raw, "truncated": choice.get("finish_reason") == "length"}


class VllmServerASR(LlamaServerASR):
    """BF16 model on the GPU: vLLM's OpenAI server, started through qwen-asr-serve (the model card's
    package, which registers the Qwen3-ASR architecture in vLLM). Same request, prompt and greedy
    decoding as the CPU path; vLLM batches the concurrent requests on the GPU (continuous batching)."""
    name = "vllm-server"
    # explicit neutral penalty: never pick one up from server-side defaults (the card uses greedy, no penalty)
    extra_body = {"model": "fihria-asr", "repetition_penalty": 1.0}

    def transcribe(self, wav_bytes: bytes, duration_s: float) -> dict:
        return super().transcribe(pad_wav(wav_bytes), duration_s)

    @property
    def version(self) -> str:
        return f"{self.cfg.model_version}@vllm-{self.build}"

    def _healthy(self) -> bool:
        try:  # /health answers 200 with an empty body; /version tells it apart from a llama-server on the port
            return "version" in _http(self.url + "/version", timeout=5) and \
                urllib.request.urlopen(self.url + "/health", timeout=5).status == 200
        except (OSError, ValueError):
            return False

    def _command(self):
        return [self.cfg.vllm_serve_bin, self.cfg.hf_model, "--served-model-name", "fihria-asr",
                "--dtype", "bfloat16", "--gpu-memory-utilization", str(self.cfg.gpu_memory_utilization),
                "--max-num-seqs", str(self.cfg.slots),
                # segments are <= 25 s (~330 audio tokens) + <= 512 output tokens
                "--max-model-len", "4096",
                # the chat template loops over content parts and keys on type == "audio"
                "--chat-template-content-format", "openai",
                "--host", "127.0.0.1", "--port", str(self.cfg.port)]

    def _check_version(self):
        self.build = _http(self.url + "/version", timeout=10)["version"]


def pad_wav(wav_bytes: bytes, min_s: float = 0.5) -> bytes:
    """Append silence up to min_s (qwen-asr never sends shorter audio). Only the request changes:
    the segment's timestamps in the database stay the VAD ones."""
    with wave.open(io.BytesIO(wav_bytes)) as w:
        params, frames = w.getparams(), w.readframes(w.getnframes())
    missing = int(min_s * params.framerate) - params.nframes
    if missing <= 0:
        return wav_bytes
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams(params)
        out.writeframes(frames + b"\0" * missing * params.sampwidth * params.nchannels)
    return buf.getvalue()


def make_asr(cfg):
    return VllmServerASR(cfg) if cfg.backend == "vllm" else LlamaServerASR(cfg)
