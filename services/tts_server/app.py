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
import threading
import wave
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

logger = logging.getLogger("tts_server")
_STATE: dict[str, object] = {
    "engine": None,
    "mode": "mock",
    "sample_rate": 24000,
    "lock": threading.Lock(),
    "cond_key": None,
}
_TAG_RE = re.compile(r"\[(chuckle|sigh|laugh)\]", re.IGNORECASE)
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097f]")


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

    if engine_name in ("chatterbox_multilingual", "multilingual"):
        try:
            import torch  # type: ignore
            from chatterbox.mtl_tts import ChatterboxMultilingualTTS  # type: ignore

            device = "cuda" if torch.cuda.is_available() else "cpu"
            if device != "cuda":
                logger.warning("CUDA not detected; falling back to mock TTS stream.")
                return None, "mock"
            model = ChatterboxMultilingualTTS.from_pretrained(device=device)
            logger.info("Loaded ChatterboxMultilingualTTS on CUDA (sr=%s)", model.sr)
            return model, "chatterbox_multilingual"
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            logger.warning("ChatterboxMultilingual unavailable (%s); trying Turbo.", exc)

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


def _ensure_min_duration_wav(ref_path: Path, min_seconds: float = 5.5) -> tuple[Path, Path | None]:
    """Repeat short reference WAVs so Chatterbox-Turbo's >5.0s conditioning check always passes."""
    try:
        with wave.open(str(ref_path), "rb") as wf:
            rate = wf.getframerate()
            nframes = wf.getnframes()
            if rate <= 0 or nframes <= 0 or (nframes / rate) >= min_seconds:
                return ref_path, None
            params = wf.getparams()
            raw_frames = wf.readframes(nframes)
    except (wave.Error, OSError):
        return ref_path, None

    repeats = max(2, math.ceil((min_seconds * rate) / nframes))
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    with wave.open(str(tmp_path), "wb") as wf_out:
        wf_out.setparams(params)
        wf_out.writeframes(raw_frames * repeats)
    return tmp_path, tmp_path


def _split_script_segments(text: str, default_lang: str = "en") -> list[tuple[str, str]]:
    """Group mixed Devanagari/Latin text into language-consistent synthesis spans."""
    cleaned = _TAG_RE.sub("", text).strip()
    if not cleaned:
        return []
    tokens = re.findall(r"\S+", cleaned)
    segments: list[tuple[str, str]] = []
    cur_lang: str | None = None
    cur_words: list[str] = []
    for tok in tokens:
        if _DEVANAGARI_RE.search(tok):
            tok_lang = "hi"
        elif re.search(r"[A-Za-z]", tok):
            tok_lang = default_lang
        else:
            tok_lang = cur_lang or default_lang
        if cur_lang is None or tok_lang == cur_lang:
            cur_lang = tok_lang
            cur_words.append(tok)
        else:
            segments.append((cur_lang, " ".join(cur_words)))
            cur_lang = tok_lang
            cur_words = [tok]
    if cur_words and cur_lang is not None:
        segments.append((cur_lang, " ".join(cur_words)))
    return segments


def _generate_chatterbox_multilingual_pcm(
    engine: object,
    text: str,
    ref_path: Path,
    sample_rate: int,
) -> Iterator[bytes]:
    """Synthesize multilingual Hindi/English PCM while caching speaker conditionals per twin WAV."""
    default_lang = os.getenv("CHATTERBOX_DEFAULT_LANG", "en").strip().lower() or "en"
    cfg_weight = float(os.getenv("CHATTERBOX_CFG_WEIGHT", "0.35"))
    exaggeration = float(os.getenv("CHATTERBOX_EXAGGERATION", "0.60"))
    temperature = float(os.getenv("CHATTERBOX_TEMPERATURE", "0.75"))
    rep_penalty = float(os.getenv("CHATTERBOX_REP_PENALTY", "1.4"))
    segments = _split_script_segments(text, default_lang=default_lang)
    if not segments:
        return

    stat = ref_path.stat()
    cond_key = (str(ref_path.resolve()), stat.st_mtime_ns, exaggeration)
    lock: threading.Lock = _STATE["lock"]  # type: ignore[assignment]
    samples_per_chunk = int(sample_rate * 0.04)

    for lang_id, seg_text in segments:
        # Never hold the model lock across `yield` inside StreamingResponse.
        with lock:
            if _STATE.get("cond_key") != cond_key:
                effective_ref, temp_ref = _ensure_min_duration_wav(ref_path)
                try:
                    engine.prepare_conditionals(str(effective_ref), exaggeration=exaggeration)  # type: ignore[attr-defined]
                finally:
                    if temp_ref is not None:
                        temp_ref.unlink(missing_ok=True)
                _STATE["cond_key"] = cond_key

            wav = engine.generate(  # type: ignore[attr-defined]
                seg_text,
                language_id=lang_id,
                audio_prompt_path=None,
                exaggeration=exaggeration,
                cfg_weight=cfg_weight,
                temperature=temperature,
                repetition_penalty=rep_penalty,
            )
            pcm = (wav.squeeze(0).clamp(-1.0, 1.0).cpu().numpy() * 32767.0).astype("<i2")

        for idx in range(0, len(pcm), samples_per_chunk):
            yield pcm[idx : idx + samples_per_chunk].tobytes()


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

        if mode == "chatterbox_multilingual":
            yield from _generate_chatterbox_multilingual_pcm(engine, req.text, ref_path, sample_rate)
            return

        # ChatterboxTurboTTS.generate returns a [1, T] tensor; stream in 40 ms PCM chunks.
        effective_ref, temp_ref = _ensure_min_duration_wav(ref_path)
        lock: threading.Lock = _STATE["lock"]  # type: ignore[assignment]
        try:
            with lock:
                wav = engine.generate(req.text, audio_prompt_path=str(effective_ref))  # type: ignore[attr-defined]
        finally:
            if temp_ref is not None:
                temp_ref.unlink(missing_ok=True)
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
