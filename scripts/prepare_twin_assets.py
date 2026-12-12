#!/usr/bin/env python3
"""Preprocess a 1-2 minute Digital Twin consent recording into normalized runtime assets.

Outputs inside --output-dir:
  - twin_consent_clip.mp4 : Spoken biometric consent archive
  - twin_speak_25fps.mp4  : Constant-FPS speaking video for MuseTalk 1.5 fine-tuning
  - twin_listen_loop.mp4  : Constant-FPS silent attentive listening loop
  - twin_portrait.png     : High-res neutral keyframe for SoulX-FlashHead / Ditto
  - twin_voice_24k.wav    : 24 kHz mono WAV speech reference for Chatterbox / CosyVoice / GPT-SoVITS
  - twin_manifest.json    : SHA-256 consent hash + media metadata
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import subprocess
import tempfile
import wave
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
import numpy as np

from agent.config import Settings

logger = logging.getLogger("prepare_twin_assets")


@dataclass
class TwinManifest:
    """Metadata and verified consent audit record for a prepared Digital Twin."""

    subject_name: str
    created_at_utc: str
    source_video_sha256: str
    total_duration_sec: float
    consent_end_sec: float
    speech_end_sec: float
    fps: int
    width: int
    height: int
    files: dict[str, str]
    consent_verified: bool = False
    consent_transcript: str = ""
    uploaded_by: str = ""


def _wav_rms(wav_path: Path) -> float:
    """Return normalized RMS amplitude [0.0, 1.0] of a PCM16 WAV file."""
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    if not raw:
        return 0.0
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return float(np.sqrt(np.mean(samples**2))) if len(samples) else 0.0


def extract_consent_audio_wav(input_video: Path, consent_end: float, out_wav: Path) -> Path:
    """Extract loudness-normalized 16 kHz mono WAV of spoken consent for STT verification."""
    raw_wav = out_wav.with_suffix(".raw.wav")
    _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_video),
            "-t",
            f"{consent_end:.3f}",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(raw_wav),
        ]
    )
    rms = _wav_rms(raw_wav)
    logger.info("Consent clip raw audio RMS=%.5f (window=%.2fs)", rms, consent_end)
    if rms < 1e-4:
        raw_wav.unlink(missing_ok=True)
        raise ValueError(
            "Consent recording audio is completely silent (RMS near zero). "
            "Check the Mic Level meter, unmute your browser/macOS microphone, and re-record."
        )

    _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(raw_wav),
            "-af",
            "highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=11",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ]
    )
    raw_wav.unlink(missing_ok=True)
    return out_wav


def transcribe_consent_audio(wav_path: Path, settings: Settings) -> str:
    """Transcribe spoken consent audio using configured Deepgram or OpenAI-compatible STT."""
    audio_bytes = wav_path.read_bytes()
    if settings.stt_provider == "deepgram" and settings.deepgram_api_key:
        resp = httpx.post(
            "https://api.deepgram.com/v1/listen?model=nova-2&smart_format=true",
            headers={
                "Authorization": f"Token {settings.deepgram_api_key}",
                "Content-Type": "audio/wav",
            },
            content=audio_bytes,
            timeout=30.0,
        )
        resp.raise_for_status()
        data = resp.json()
        transcript = (
            data.get("results", {})
            .get("channels", [{}])[0]
            .get("alternatives", [{}])[0]
            .get("transcript", "")
            .strip()
        )
        logger.info("Deepgram consent transcript=%r", transcript)
        return transcript

    base_url = settings.stt_base_url.rstrip("/") if settings.stt_base_url else "https://api.openai.com/v1"
    api_key = settings.openai_api_key or ("local-oss-key" if settings.stt_base_url else "")
    if not api_key:
        raise ValueError(
            "Consent verification requires DEEPGRAM_API_KEY, STT_BASE_URL, or OPENAI_API_KEY "
            "(or set REQUIRE_CONSENT_VERIFICATION=false explicitly for offline dev)."
        )
    model = settings.stt_model if settings.stt_base_url else "gpt-4o-mini-transcribe"
    resp = httpx.post(
        f"{base_url}/audio/transcriptions",
        headers={"Authorization": f"Bearer {api_key}"},
        data={"model": model},
        files={"file": ("consent.wav", audio_bytes, "audio/wav")},
        timeout=30.0,
    )
    resp.raise_for_status()
    return str(resp.json().get("text", "")).strip()


def verify_consent_transcript(transcript: str, subject_name: str) -> None:
    """Reject uploads unless spoken transcript includes consent intent and subject name."""
    lower = transcript.lower().strip()
    if not lower:
        raise ValueError("Spoken consent clip produced an empty transcript.")
    has_consent = bool(re.search(r"\bconsent\b", lower))
    has_twin_scope = any(
        term in lower for term in ("digital twin", "twin", "replica", "voice", "likeness")
    )
    if not (has_consent and has_twin_scope):
        raise ValueError(
            f"Consent clip transcript ({transcript!r}) must explicitly state consent to create a "
            "digital twin of your voice or likeness."
        )

    clean_subject = re.sub(r"\s*[\(\[].*?[\)\]]", "", subject_name).strip().lower()
    subject_tokens = [tok for tok in re.findall(r"[a-z0-9]+", clean_subject) if len(tok) >= 2]
    transcript_tokens = set(re.findall(r"[a-z0-9]+", lower))
    missing = [tok for tok in subject_tokens if tok not in transcript_tokens]
    if not subject_tokens or missing:
        raise ValueError(
            f"Spoken consent clip ({transcript!r}) must mention the twin subject name "
            f"'{subject_name.strip()}'."
        )


def verify_spoken_consent_from_video(
    input_video: Path,
    consent_end: float,
    subject_name: str,
    settings: Settings,
) -> str:
    """Extract consent audio segment, transcribe via STT, and verify spoken consent + subject name."""
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=True) as tmp_wav:
        wav_path = extract_consent_audio_wav(input_video, consent_end, Path(tmp_wav.name))
        transcript = transcribe_consent_audio(wav_path, settings)
    verify_consent_transcript(transcript, subject_name)
    return transcript


def _run(cmd: list[str]) -> str:
    """Run a subprocess command and raise a clear error if it fails."""
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stderr}")
    return proc.stdout


def _parse_float(value: object) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.upper() == "N/A":
        return None
    try:
        parsed = float(text)
    except ValueError:
        return None
    return parsed if parsed > 0.0 else None


def _probe_packet_duration_sec(video_path: Path) -> float | None:
    """Measure media duration from packet timestamps (handles headerless MediaRecorder WebM)."""
    max_end = 0.0
    for selector in ("a:0", "v:0"):
        proc = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                selector,
                "-show_entries",
                "packet=pts_time,duration_time",
                "-of",
                "csv=p=0",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout:
            continue
        for line in proc.stdout.splitlines():
            parts = line.split(",")
            pts = _parse_float(parts[0]) if parts else None
            dur = _parse_float(parts[1]) if len(parts) > 1 else 0.0
            if pts is not None:
                max_end = max(max_end, pts + (dur or 0.0))
    return max_end if max_end > 0.0 else None


def probe_video(video_path: Path) -> tuple[float, bool]:
    """Return (duration_seconds, has_audio) using ffprobe, including headerless WebM fallback."""
    out = _run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,duration",
            "-of",
            "json",
            str(video_path),
        ]
    )
    info = json.loads(out)
    streams = info.get("streams", [])
    has_audio = any(s.get("codec_type") == "audio" for s in streams)

    duration = _parse_float(info.get("format", {}).get("duration"))
    if duration is None:
        for stream in streams:
            duration = _parse_float(stream.get("duration"))
            if duration is not None:
                break
    if duration is None:
        duration = _probe_packet_duration_sec(video_path)
    if duration is None or duration <= 0.0:
        raise ValueError("Could not determine video duration; record at least 5 seconds cleanly.")
    return round(duration, 3), has_audio


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest for biometric consent provenance."""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def prepare_twin_assets(
    input_video: Path,
    output_dir: Path,
    subject_name: str,
    consent_end: float = 15.0,
    speech_end: float = 75.0,
    fps: int = 25,
    width: int = 720,
    height: int = 720,
    consent_verified: bool = False,
    consent_transcript: str = "",
    uploaded_by: str = "",
) -> TwinManifest:
    """Split, normalize, and verify a Digital Twin consent recording."""
    if not input_video.exists():
        raise FileNotFoundError(f"Input video not found: {input_video}")
    if consent_end <= 0 or speech_end <= consent_end:
        raise ValueError("Timestamps must satisfy 0 < consent_end < speech_end")

    duration, has_audio = probe_video(input_video)
    if not has_audio:
        raise ValueError(f"Input video has no audio stream: {input_video}")
    if duration <= speech_end + 1.0:
        raise ValueError(
            f"Input duration ({duration:.1f}s) must exceed speech_end ({speech_end:.1f}s) "
            "by at least 1 second so a listening loop exists."
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    scale_filter = (
        f"fps={fps},scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height}"
    )

    consent_mp4 = output_dir / "twin_consent_clip.mp4"
    speak_mp4 = output_dir / f"twin_speak_{fps}fps.mp4"
    listen_mp4 = output_dir / "twin_listen_loop.mp4"
    portrait_png = output_dir / "twin_portrait.png"
    voice_wav = output_dir / "twin_voice_24k.wav"

    # 1. Archive spoken biometric consent segment with audio intact.
    _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_video),
            "-t",
            f"{consent_end:.3f}",
            "-vf",
            scale_filter,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(consent_mp4),
        ]
    )

    # 2. Extract constant-FPS speaking video (video-only) for MuseTalk / visual fine-tuning.
    _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_video),
            "-ss",
            f"{consent_end:.3f}",
            "-to",
            f"{speech_end:.3f}",
            "-vf",
            scale_filter,
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(speak_mp4),
        ]
    )

    # 3. Extract silent attentive listening segment (video-only).
    _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_video),
            "-ss",
            f"{speech_end:.3f}",
            "-vf",
            scale_filter,
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(listen_mp4),
        ]
    )

    # 4. Extract crisp neutral keyframe from the start of the listening segment.
    _run(
        [
            "ffmpeg",
            "-y",
            "-ss",
            "0.2",
            "-i",
            str(listen_mp4),
            "-frames:v",
            "1",
            str(portrait_png),
        ]
    )

    # 5. Extract 24 kHz mono PCM WAV with light high-pass filter & loudness norm for TTS cloning.
    # Include the spoken consent segment when post-consent speech alone is under 8s so TTS gets >=7s clean speech.
    voice_start = 0.0 if (speech_end - consent_end) < 8.0 else consent_end
    voice_end = min(speech_end, voice_start + 20.0)
    _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_video),
            "-ss",
            f"{voice_start:.3f}",
            "-to",
            f"{voice_end:.3f}",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-af",
            "highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=11",
            "-c:a",
            "pcm_s16le",
            str(voice_wav),
        ]
    )

    manifest = TwinManifest(
        subject_name=subject_name,
        created_at_utc=datetime.now(UTC).isoformat(),
        source_video_sha256=sha256_file(input_video),
        total_duration_sec=round(duration, 3),
        consent_end_sec=consent_end,
        speech_end_sec=speech_end,
        fps=fps,
        width=width,
        height=height,
        files={
            "consent_clip": str(consent_mp4),
            "speak_video": str(speak_mp4),
            "listen_loop": str(listen_mp4),
            "portrait": str(portrait_png),
            "voice_wav": str(voice_wav),
        },
        consent_verified=consent_verified,
        consent_transcript=consent_transcript,
        uploaded_by=uploaded_by,
    )
    (output_dir / "twin_manifest.json").write_text(
        json.dumps(asdict(manifest), indent=2), encoding="utf-8"
    )
    return manifest


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Preprocess a 1-2 minute consent video into Live AI Human Twin assets."
    )
    parser.add_argument("--input-video", required=True, type=Path, help="Raw MP4/MOV consent video")
    parser.add_argument(
        "--output-dir", default=Path("twins/default"), type=Path, help="Output twin folder"
    )
    parser.add_argument("--subject-name", default="Alex", help="Human subject display name")
    parser.add_argument("--consent-end", type=float, default=15.0, help="End of spoken consent (s)")
    parser.add_argument("--speech-end", type=float, default=75.0, help="End of speech segment (s)")
    parser.add_argument("--fps", type=int, default=25, help="Target constant frame rate")
    parser.add_argument("--width", type=int, default=720, help="Output crop width")
    parser.add_argument("--height", type=int, default=720, help="Output crop height")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    manifest = prepare_twin_assets(
        input_video=args.input_video,
        output_dir=args.output_dir,
        subject_name=args.subject_name,
        consent_end=args.consent_end,
        speech_end=args.speech_end,
        fps=args.fps,
        width=args.width,
        height=args.height,
    )
    print(json.dumps(asdict(manifest), indent=2))


if __name__ == "__main__":
    main()
