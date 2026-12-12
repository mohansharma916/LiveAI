"""Server-side vocal emotion estimation (SenseVoiceSmall) and multimodal cue fusion."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import numpy as np

logger = logging.getLogger("perception")

_TAG_RE = re.compile(r"<\|([^|]+)\|>")

_EMOTION_MAP = {
    "HAPPY": "happy/warm",
    "SAD": "subdued/sad",
    "ANGRY": "frustrated/tense",
    "NEUTRAL": "calm/neutral",
    "FEARFUL": "anxious",
    "DISGUSTED": "skeptical",
    "SURPRISED": "surprised",
}


@dataclass(frozen=True)
class VocalEmotionResult:
    """Parsed emotion and acoustic event state from SenseVoice or fallback."""

    emotion: str
    event: str | None = None
    source: str = "sensevoice"


def parse_sensevoice_tags(raw_text: str) -> VocalEmotionResult:
    """Parse <|lang|><|EMOTION|><|Event|> tags emitted by SenseVoiceSmall."""
    tags = _TAG_RE.findall(raw_text)
    emotion = "calm/neutral"
    event: str | None = None

    for tag in tags:
        upper = tag.upper()
        if upper in _EMOTION_MAP:
            emotion = _EMOTION_MAP[upper]
        elif upper in {"LAUGHTER", "SIGH", "CRY", "COUGH"}:
            event = upper.lower()

    return VocalEmotionResult(emotion=emotion, event=event, source="sensevoice")


class VocalEmotionEstimator:
    """Estimates speaker vocal emotion using SenseVoiceSmall when installed, else RMS cadence."""

    def __init__(self, *, model_id: str = "iic/SenseVoiceSmall", device: str = "cuda:0") -> None:
        self._model = None
        try:
            import torch  # type: ignore
            from funasr import AutoModel  # type: ignore

            target_dev = device if (device.startswith("cuda") and torch.cuda.is_available()) else "cpu"
            self._model = AutoModel(model=model_id, device=target_dev)
            logger.info("Loaded SenseVoiceSmall (%s) on %s", model_id, target_dev)
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            logger.info("SenseVoice unavailable (%s); using lightweight acoustic energy cue.", exc)

    def estimate_from_pcm16(self, pcm_s16le: bytes, sample_rate: int = 16000) -> VocalEmotionResult:
        """Analyze a ~1.5-3s speech PCM buffer for emotional tone."""
        audio = np.frombuffer(pcm_s16le, dtype=np.int16).astype(np.float32) / 32768.0
        if len(audio) < sample_rate // 2:
            return VocalEmotionResult(emotion="calm/neutral", source="energy_fallback")

        if self._model is not None:
            try:
                res = self._model.generate(
                    input=audio,
                    language="auto",
                    use_itn=False,
                    ban_emo_unk=False,
                )
                raw = res[0].get("text", "") if res else ""
                return parse_sensevoice_tags(raw)
            except (RuntimeError, ValueError, KeyError, IndexError) as exc:
                logger.debug("SenseVoice inference error: %s", exc)

        rms = float(np.sqrt(np.mean(audio**2)))
        if rms > 0.14:
            return VocalEmotionResult(emotion="high-energy/emphatic", source="energy_fallback")
        if rms < 0.025:
            return VocalEmotionResult(emotion="quiet/hesitant", source="energy_fallback")
        return VocalEmotionResult(emotion="calm/neutral", source="energy_fallback")


ALLOWED_VISUAL_CUES = frozenset(
    {
        "smiling/warm",
        "furrowed/concerned",
        "curious/surprised",
        "glancing away",
        "attentive/neutral",
    }
)


def sanitize_visual_cues(raw_summary: str | None) -> str | None:
    """Accept ONLY the fixed MediaPipe blendshape labels, blocking arbitrary prompt injection."""
    if not raw_summary:
        return None
    accepted: list[str] = []
    for token in raw_summary.split(","):
        cleaned = token.strip().lower()
        if cleaned in ALLOWED_VISUAL_CUES and cleaned not in accepted:
            accepted.append(cleaned)
    return ", ".join(accepted) if accepted else None


def fuse_perception_cues(visual_summary: str | None, vocal: VocalEmotionResult | None) -> str | None:
    """Combine allowlisted browser MediaPipe cues and server vocal cues into a concise LLM cue."""
    parts: list[str] = []
    safe_visual = sanitize_visual_cues(visual_summary)
    if safe_visual:
        parts.append(f"face={safe_visual}")
    if vocal:
        vocal_desc = vocal.emotion if not vocal.event else f"{vocal.emotion} ({vocal.event})"
        parts.append(f"voice={vocal_desc}")
    return "; ".join(parts) if parts else None
