"""Typed runtime configuration loaded from environment variables."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central settings for the Live AI Human agent, TTS, avatar worker, and Meet bridge."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # LiveKit
    livekit_url: str = "ws://localhost:7880"
    livekit_public_url: str = "ws://localhost:7880"
    livekit_api_key: str = "devkey"
    livekit_api_secret: str = "secret_replace_with_32_plus_chars_for_prod"
    livekit_agent_name: str = "liveai-human-twin"

    # Cloud / Hybrid / Open-Source AI APIs
    deepgram_api_key: str = ""
    google_api_key: str = ""
    openai_api_key: str = ""
    stt_provider: Literal["deepgram", "openai_compatible"] = "deepgram"
    stt_model: str = "nova-3"
    stt_language: str = "multi"
    stt_base_url: str = ""
    llm_provider: Literal["google", "openai", "openai_compatible"] = "google"
    llm_model: str = "gemini-3.5-flash-lite"
    llm_base_url: str = ""

    # TTS Service
    tts_engine: Literal[
        "chatterbox", "chatterbox_multilingual", "cosyvoice", "macos_say", "mock"
    ] = "chatterbox"
    tts_server_url: str = "http://127.0.0.1:8001"
    twin_voice_ref_path: Path = Path("./twins/default/twin_voice_24k.wav")
    tts_sample_rate: int = 24000

    # Control API & Twins Storage
    control_api_port: int = 8004
    control_api_token: str = ""
    cors_allow_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    require_consent_verification: bool = True
    twins_dir: Path = Path("./twins")

    # Avatar Worker
    avatar_engine: Literal["loop_preview", "musetalk", "flashhead"] = "loop_preview"
    avatar_worker_url: str = "http://127.0.0.1:8002"
    avatar_max_sessions: int = Field(default=3, ge=1, le=16)
    avatar_listen_video: Path = Path("./twins/default/twin_listen_loop.mp4")
    avatar_speak_video: Path = Path("./twins/default/twin_speak_25fps.mp4")
    avatar_portrait_path: Path = Path("./twins/default/twin_portrait.png")
    avatar_fps: int = 25
    avatar_width: int = 720
    avatar_height: int = 720
    avatar_worker_identity: str = "twin-avatar-worker"

    # Cross-Call Memory (Mem0 + Qdrant)
    mem0_enabled: bool = True
    qdrant_host: str = "127.0.0.1"
    qdrant_port: int = 6333
    mem0_recall_timeout_ms: int = Field(default=350, ge=50, le=2000)

    # Persona, Naturalness & Legal Guardrails
    twin_display_name: str = "Alex"
    twin_persona_prompt: str = (
        "You are Alex, a warm, articulate conversational partner speaking on a live video call."
    )
    emotion_perception_enabled: bool = True
    ai_disclosure_on_join: bool = True

    # Meeting Bot Bridge (Google Meet / Zoom / Teams)
    meeting_bot_provider: Literal["attendee", "recall"] = "attendee"
    attendee_api_url: str = "http://127.0.0.1:8000"
    attendee_api_token: str = ""
    attendee_webhook_secret: str = ""
    recall_api_url: str = "https://us-west-2.recall.ai"
    recall_api_key: str = ""
    web_app_public_url: str = "http://localhost:5173"


def load_settings() -> Settings:
    """Return validated application settings."""
    return Settings()
