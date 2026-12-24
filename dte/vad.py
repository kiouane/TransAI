"""Silero VAD (ONNX, no torch) and segmentation into ASR-sized chunks with absolute timestamps.

The ONNX call mirrors silero-vad's OnnxWrapper: 512-sample windows at 16 kHz, each prefixed
with the last 64 samples of the previous window (the "context") and a carried 2x1x128 state.
"""
import io
import wave
from pathlib import Path

import numpy as np

SR = 16000
WIN = 512
CTX = 64


class SileroVAD:
    def __init__(self, model_path: Path):
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        self.session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"], sess_options=opts)

    def probabilities(self, wav_path: Path, block_windows: int = 2000) -> np.ndarray:
        """Speech probability per 32 ms window. Reads the wav in blocks so 10-hour streams fit in RAM."""
        state = np.zeros((2, 1, 128), dtype=np.float32)
        context = np.zeros((1, CTX), dtype=np.float32)
        sr = np.array(SR, dtype=np.int64)
        probs = []
        with wave.open(str(wav_path), "rb") as w:
            assert w.getframerate() == SR and w.getnchannels() == 1 and w.getsampwidth() == 2, "need 16 kHz mono s16"
            while True:
                raw = w.readframes(WIN * block_windows)
                if not raw:
                    break
                audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                if len(audio) % WIN:
                    audio = np.pad(audio, (0, WIN - len(audio) % WIN))
                for chunk in audio.reshape(-1, WIN):
                    x = np.concatenate([context, chunk[None, :]], axis=1)
                    out, state = self.session.run(None, {"input": x, "state": state, "sr": sr})
                    context = x[:, -CTX:]
                    probs.append(float(out[0][0]))
        return np.array(probs, dtype=np.float32)


def speech_regions(probs, threshold=0.5, min_speech_s=0.25, min_silence_s=0.3, pad_s=0.1, total_s=None):
    """silero-vad's get_speech_timestamps hysteresis, in seconds. Regions never overlap."""
    step = WIN / SR
    neg = max(threshold - 0.15, 0.01)
    total_s = total_s if total_s is not None else len(probs) * step
    regions, triggered, start, temp_end = [], False, 0.0, None
    for i, p in enumerate(probs):
        t = i * step
        if p >= threshold:
            temp_end = None
            if not triggered:
                triggered, start = True, t
        elif p < neg and triggered:
            temp_end = t if temp_end is None else temp_end
            if t - temp_end >= min_silence_s:
                if temp_end - start >= min_speech_s:
                    regions.append([start, temp_end])
                triggered, temp_end = False, None
    if triggered and total_s - start >= min_speech_s:
        regions.append([start, total_s])
    for i, r in enumerate(regions):  # pad, but split the gap in half when neighbours are close
        lo = 0.0 if i == 0 else (regions[i - 1][1] + r[0]) / 2
        hi = total_s if i == len(regions) - 1 else (r[1] + regions[i + 1][0]) / 2
        r[0], r[1] = max(lo, r[0] - pad_s), min(hi, r[1] + pad_s)
    return [(round(a, 3), round(b, 3)) for a, b in regions]


def quietest_point(probs, lo_s, hi_s):
    step = WIN / SR
    lo, hi = int(lo_s / step), max(int(lo_s / step) + 1, int(hi_s / step))
    window = probs[lo:hi]
    return (lo + int(np.argmin(window))) * step if len(window) else (lo_s + hi_s) / 2


def segment(probs, regions, max_s=25.0, merge_gap_s=1.0):
    """Merge nearby speech regions up to max_s, splitting over-long speech at its quietest point."""
    pieces = []
    for a, b in regions:
        while b - a > max_s:
            cut = round(quietest_point(probs, a + max_s * 0.6, a + max_s), 3)
            pieces.append((a, cut))
            a = cut
        pieces.append((a, b))
    merged = []
    for a, b in pieces:
        if merged and a - merged[-1][1] <= merge_gap_s and b - merged[-1][0] <= max_s:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return merged


def wav_slice(wav_path: Path, start_s: float, end_s: float) -> bytes:
    """WAV bytes for [start, end) of a 16 kHz mono file, read by seeking (no full load)."""
    with wave.open(str(wav_path), "rb") as w:
        first = int(start_s * SR)
        w.setpos(min(first, w.getnframes()))
        frames = w.readframes(max(0, int(end_s * SR) - first))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SR)
        out.writeframes(frames)
    return buf.getvalue()


def wav_duration(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as w:
        return w.getnframes() / w.getframerate()
