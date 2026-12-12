"""Tests for twin_id metadata, agent dispatch JWTs, shared bridge builder, and eval suite."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import jwt

from agent.config import Settings
from agent.twin_registry import resolve_twin_profile, sanitize_twin_id
from integrations.meeting_bot import (
    _bridge_page_url,
    launch_attendee_bot,
    launch_recall_bot,
    mint_livekit_token,
)
from scripts.eval_conversation import run_conversation_eval
from scripts.prepare_twin_assets import prepare_twin_assets
from scripts.train_twin import prepare_twin_training_artifacts


def test_twin_id_sanitization_and_manifest_resolution(tmp_path: Path) -> None:
    assert sanitize_twin_id("../../etc/passwd") == "etc-passwd"
    assert sanitize_twin_id("  Maya Lin! ") == "maya-lin"
    assert sanitize_twin_id("") == "default"

    maya_dir = tmp_path / "maya"
    maya_dir.mkdir()
    (maya_dir / "twin_manifest.json").write_text(
        json.dumps(
            {
                "subject_name": "Maya",
                "files": {
                    "listen_loop": str(maya_dir / "listen.mp4"),
                    "speak_video": str(maya_dir / "speak.mp4"),
                    "portrait": str(maya_dir / "portrait.png"),
                    "voice_wav": str(maya_dir / "voice.wav"),
                },
            }
        ),
        encoding="utf-8",
    )

    settings = Settings(twins_dir=tmp_path)
    profile = resolve_twin_profile(settings, "Maya")
    assert profile.twin_id == "maya"
    assert profile.display_name == "Maya"
    assert profile.voice_wav == maya_dir / "voice.wav"


def test_token_embeds_twin_id_and_agent_dispatch(monkeypatch) -> None:
    settings = Settings(
        livekit_api_key="testkey",
        livekit_api_secret="super_secret_32_characters_long_key",
        attendee_api_token="att-tok",
        recall_api_key="rec-tok",
    )
    token = mint_livekit_token(
        settings,
        room_name="demo-room",
        identity="caller-1",
        display_name="Caller",
        metadata=json.dumps({"twin_id": "maya"}),
    )
    claims = jwt.decode(token, settings.livekit_api_secret, algorithms=["HS256"])
    assert json.loads(claims["metadata"]) == {"twin_id": "maya"}
    assert claims["roomConfig"]["agents"] == [{"agentName": "liveai-human-twin"}]

    bridge_url = _bridge_page_url(
        settings, room_name="r-123", twin_id="maya", identity_prefix="meet-bridge"
    )
    assert "bot=1" in bridge_url and "room=r-123" in bridge_url

    posts: list[tuple[str, dict]] = []

    class _FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"ok": True}

    def _fake_post(url: str, *, json: dict, **_kwargs):
        posts.append((url, json))
        return _FakeResp()

    monkeypatch.setattr("integrations.meeting_bot.httpx.post", _fake_post)
    launch_attendee_bot(settings, "https://meet.google.com/abc", room_name="r-1", twin_id="maya")
    launch_recall_bot(settings, "https://meet.google.com/xyz", room_name="r-2", twin_id="maya")
    assert "room=r-1" in posts[0][1]["voice_agent_settings"]["url"]
    assert "room=r-2" in posts[1][1]["output_media"]["camera"]["config"]["url"]


def test_train_twin_slices_voice_and_generates_musetalk_yaml(tmp_path: Path) -> None:
    raw_mp4 = tmp_path / "raw.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x240:rate=25:duration=8",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=220:sample_rate=48000:duration=8",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(raw_mp4),
        ],
        check=True,
        capture_output=True,
    )

    twin_dir = tmp_path / "alex"
    prepare_twin_assets(
        input_video=raw_mp4,
        output_dir=twin_dir,
        subject_name="Alex",
        consent_end=1.5,
        speech_end=6.5,
        fps=25,
        width=256,
        height=256,
    )
    manifest = prepare_twin_training_artifacts(twin_dir, run_musetalk_bake=False)
    assert manifest["voice_segment_count"] >= 1
    assert "flashhead" in manifest["ready_engines"]
    assert (twin_dir / "musetalk_realtime.yaml").exists()


def test_conversation_eval_suite_passes() -> None:
    report = run_conversation_eval()
    assert report["passed"] is True
