"""GPU streaming TTS microservice supporting Chatterbox-Turbo (MIT), CosyVoice, macOS say, and mock."""

from __future__ import annotations

import argparse
import io
import logging
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

logger = logging.getLogger("tts_server")
_STATE: dict[str, object] = {"engine": None, "mode": "mock", "sample_rate": 24000}


class SynthesizeRequest(BaseModel):
    """Payload for streaming TTS synthesis."""

    text: str = Field(..., min_length=1)
    voice_ref_path: str | None = None
    sample_rate: int = 24000


def _pcm16_from_float(samples: list[float]) -> bytes:
    """Convert normalized [-1.0, 1.0] floats to 16-bit little-endian PCM bytes."""
    buf = io.BytesIO()
    for s in samples:
        clamped = max(-1.0, min(1.0, float(s)))
        buf.write(struct.pack("<h", int(clamped * 32767)))
    return buf.getvalue()


def _mock_pcm_stream(text: str, sample_rate: int) -> Iterator[bytes]:
    """Generate clean speech-paced comfort audio chunks for CPU/macOS integration testing."""
    duration_sec = max(0.25, min(6.0, len(text.split()) * 0.28))
    chunk_samples = int(sample_rate * 0.04)  # 40 ms chunks (25 fps aligned)
    total_samples = int(duration_sec * sample_rate)
    freq = 185.0
    for start in range(0, total_samples, chunk_samples):
        end = min(total_samples, start + chunk_samples)
        chunk = [
            0.08 * math.sin(2.0 * math.pi * freq * (i / sample_rate))
            for i in range(start, end)
        ]
        yield _pcm16_from_float(chunk)


def _macos_say_pcm_stream(text: str, sample_rate: int) -> Iterator[bytes]:
    """Synthesize intelligible spoken English on macOS dev machines via native /usr/bin/say."""
    spoken = re.sub(r"\[(chuckle|sigh|laugh)\]", "", text, flags=re.IGNORECASE).strip()
    if not spoken:
        return
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=True) as tmp:
        subprocess.run(
            [
                "say",
                "--file-format=WAVE",
                f"--data-format=LEI16@{sample_rate}",
                "-o",
                tmp.name,
                "--",
                spoken,
            ],
            check=True,
            capture_output=True,
        )
        with wave.open(tmp.name, "rb") as wf:
            pcm = wf.readframes(wf.getnframes())
    chunk_bytes = int(sample_rate * 0.04) * 2
    for idx in range(0, len(pcm), chunk_bytes):
        yield pcm[idx : idx + chunk_bytes]


def _load_tts_engine() -> tuple[object, str]:
    """Load ChatterboxTurboTTS or CosyVoice 2/3 on CUDA when enabled, macOS say, or mock mode."""
    if os.getenv("TTS_MOCK", "false").lower() == "true":
        return None, "mock"

    engine_name = os.getenv("TTS_ENGINE", "chatterbox").lower()
    if engine_name == "mock":
        return None, "mock"

    if engine_name == "macos_say":
        if sys.platform == "darwin" and shutil.which("say"):
            logger.info("Using native macOS 'say' synthesizer for audible local testing.")
            return True, "macos_say"
        logger.warning("macOS 'say' unavailable; falling back to mock TTS stream.")
        return None, "mock"

    if engine_name == "cosyvoice":
        try:
            repo_dir = Path(os.getenv("COSYVOICE_REPO_DIR", "./third_party/CosyVoice"))
            model_dir = os.getenv("COSYVOICE_MODEL_DIR", "FunAudioLLM/CosyVoice2-0.5B")
            if repo_dir.exists() and str(repo_dir) not in sys.path:
                sys.path.insert(0, str(repo_dir))
            from cosyvoice.cli.cosyvoice import CosyVoice2  # type: ignore

            model = CosyVoice2(model_dir, load_jit=False, load_trt=False, fp16=True)
            logger.info("Loaded CosyVoice2 (%s)", model_dir)
            return model, "cosyvoice"
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            logger.warning("CosyVoice unavailable (%s); falling back to mock TTS stream.", exc)
            return None, "mock"

    try:
        import torch  # type: ignore
        from chatterbox.tts_turbo import ChatterboxTurboTTS  # type: ignore

        device = "cuda" if torch.cuda.is_available() else "cpu"
        if device != "cuda":
            logger.warning("CUDA not detected; falling back to mock TTS stream.")
            return None, "mock"
        model = ChatterboxTurboTTS.from_pretrained(device=device)
        logger.info("Loaded ChatterboxTurboTTS on CUDA (sr=%s)", model.sr)
        return model, "chatterbox_turbo"
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        logger.warning("Chatterbox unavailable (%s); using mock TTS stream.", exc)
        return None, "mock"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    model, mode = _load_tts_engine()
    _STATE["engine"] = model
    _STATE["mode"] = mode
    if model is not None and hasattr(model, "sr"):
        _STATE["sample_rate"] = int(model.sr)
    elif mode == "cosyvoice" and model is not None and hasattr(model, "sample_rate"):
        _STATE["sample_rate"] = int(model.sample_rate)
    yield


app = FastAPI(title="Live AI Human TTS Server", version="0.2.0", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, object]:
    """Return engine readiness and sample rate."""
    return {"status": "ok", "mode": _STATE["mode"], "sample_rate": _STATE["sample_rate"]}


@app.post("/v1/tts/stream")
def tts_stream(req: SynthesizeRequest) -> StreamingResponse:
    """Stream raw s16le mono PCM chunks for the requested text."""
    mode = _STATE["mode"]
    engine = _STATE["engine"]
    sample_rate = int(_STATE["sample_rate"])

    if mode == "mock" or engine is None:
        return StreamingResponse(_mock_pcm_stream(req.text, req.sample_rate), media_type="audio/pcm")

    if mode == "macos_say":
        return StreamingResponse(
            _macos_say_pcm_stream(req.text, req.sample_rate), media_type="audio/pcm"
        )

    ref_path = Path(req.voice_ref_path or os.getenv("TWIN_VOICE_REF_PATH", ""))
    if not ref_path.exists():
        raise HTTPException(status_code=400, detail=f"Voice reference WAV not found: {ref_path}")

    def _generate_chunks() -> Iterator[bytes]:
        if mode == "cosyvoice":
            prompt_text = os.getenv(
                "COSYVOICE_PROMPT_TEXT", "Hello, this is my natural conversational voice."
            )
            for out in engine.inference_zero_shot(  # type: ignore[attr-defined]
                req.text, prompt_text, str(ref_path), stream=True
            ):
                tensor = out["tts_speech"]
                pcm = (tensor.squeeze(0).clamp(-1.0, 1.0).cpu().numpy() * 32767.0).astype("<i2")
                yield pcm.tobytes()
            return

        # ChatterboxTurboTTS.generate returns a [1, T] tensor; stream in 40 ms PCM chunks.
        wav = engine.generate(req.text, audio_prompt_path=str(ref_path))  # type: ignore[attr-defined]
        pcm = (wav.squeeze(0).clamp(-1.0, 1.0).cpu().numpy() * 32767.0).astype("<i2")
        samples_per_chunk = int(sample_rate * 0.04)
        for idx in range(0, len(pcm), samples_per_chunk):
            yield pcm[idx : idx + samples_per_chunk].tobytes()

    return StreamingResponse(_generate_chunks(), media_type="audio/pcm")


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port)
