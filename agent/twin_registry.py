"""Shared Digital Twin manifest resolver used by both Agent and Avatar Worker."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from agent.config import Settings


@dataclass(frozen=True)
class TwinProfile:
    """Resolved runtime asset paths and metadata for a Digital Twin."""

    twin_id: str
    display_name: str
    listen_video: Path
    speak_video: Path
    portrait_path: Path
    voice_wav: Path
    voice_prompt_text: str | None = None


def sanitize_twin_id(twin_id: str | None) -> str:
    """Normalize and guard twin_id against path traversal."""
    if not twin_id:
        return "default"
    cleaned = re.sub(r"[^a-z0-9_-]+", "-", twin_id.strip().lower()).strip("-")
    return cleaned or "default"


def resolve_twin_profile(settings: Settings, twin_id: str | None = None) -> TwinProfile:
    """Resolve asset paths from twins/<twin_id>/twin_manifest.json with clean fallbacks."""
    safe_id = sanitize_twin_id(twin_id)
    twin_dir = settings.twins_dir / safe_id
    manifest_path = twin_dir / "twin_manifest.json"

    display_name = settings.twin_display_name
    listen_video = settings.avatar_listen_video
    speak_video = settings.avatar_speak_video
    portrait_path = settings.avatar_portrait_path
    voice_wav = settings.twin_voice_ref_path
    voice_prompt_text: str | None = None

    if manifest_path.exists():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            files = data.get("files", {})
            display_name = str(data.get("subject_name") or display_name)
            listen_video = Path(files.get("listen_loop", listen_video))
            speak_video = Path(files.get("speak_video", speak_video))
            portrait_path = Path(files.get("portrait", portrait_path))
            voice_wav = Path(files.get("voice_wav", voice_wav))
            transcript = str(data.get("consent_transcript") or "").strip()
            voice_prompt_text = transcript or None
        except (OSError, json.JSONDecodeError):
            pass

    return TwinProfile(
        twin_id=safe_id,
        display_name=display_name,
        listen_video=listen_video,
        speak_video=speak_video,
        portrait_path=portrait_path,
        voice_wav=voice_wav,
        voice_prompt_text=voice_prompt_text,
    )
