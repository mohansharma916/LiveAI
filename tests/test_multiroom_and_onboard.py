"""Tests for multi-room GPU session isolation, slot cleanup, consent check, and duplicate twin guards."""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient

import services.avatar_worker.worker as worker_mod
from agent.avatar_output import AvatarAudioOutput
from services.control_api.app import app as control_app


def _make_test_mp4(path: Path, duration: int = 6) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size=320x240:rate=25:duration={duration}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=330:sample_rate=48000:duration={duration}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(path),
        ],
        check=True,
        capture_output=True,
    )


def test_control_api_onboard_verifies_consent_and_blocks_overwrite(
    tmp_path: Path, monkeypatch
) -> None:
    raw_mp4 = tmp_path / "maya_raw.mp4"
    _make_test_mp4(raw_mp4)

    twins_root = tmp_path / "twins_store"
    monkeypatch.setenv("TWINS_DIR", str(twins_root))
    monkeypatch.setenv("CONTROL_API_TOKEN", "ctrl-secret")
    monkeypatch.setenv("REQUIRE_CONSENT_VERIFICATION", "true")

    spoken_text = {
        "value": "I, Maya Test, consent to the creation of a digital twin of my voice and likeness."
    }

    def _fake_transcribe(_wav_path: Path, _settings) -> str:
        return spoken_text["value"]

    monkeypatch.setattr("scripts.prepare_twin_assets.transcribe_consent_audio", _fake_transcribe)

    headers = {"X-Control-Token": "ctrl-secret", "X-Authenticated-User": "owner-maya"}
    with TestClient(control_app) as client:
        # 1. Tampered / non-matching transcript is rejected cleanly
        spoken_text["value"] = "Today we are discussing quarterly financial projections."
        with raw_mp4.open("rb") as fh:
            bad_resp = client.post(
                "/api/twins/onboard",
                data={"subject_name": "Maya Test"},
                files={"video": ("maya_raw.mp4", fh, "video/mp4")},
                headers=headers,
            )
        assert bad_resp.status_code == 400
        assert "consent" in bad_resp.json()["detail"].lower()

        # 2. Valid spoken consent succeeds and records transcript + uploader
        spoken_text["value"] = (
            "I, Maya Test, consent to the creation and use of a digital twin replica of my voice."
        )
        with raw_mp4.open("rb") as fh:
            resp = client.post(
                "/api/twins/onboard",
                data={"subject_name": "Maya Test"},
                files={"video": ("maya_raw.mp4", fh, "video/mp4")},
                headers=headers,
            )
        assert resp.status_code == 200, resp.text
        twin = resp.json()["twin"]
        assert twin["id"] == "maya-test"
        assert twin["consent_verified"] is True
        assert twin["uploaded_by"] == "owner-maya"
        assert "Maya Test" in twin["consent_transcript"]
        assert (twins_root / "maya-test" / "twin_voice_24k.wav").exists()

        saved_manifest = json.loads((twins_root / "maya-test" / "twin_manifest.json").read_text())
        assert saved_manifest["consent_verified"] is True
        assert saved_manifest["uploaded_by"] == "owner-maya"

        # 3. Duplicate upload for existing twin ID returns 409 Conflict (prevents overwrite)
        with raw_mp4.open("rb") as fh:
            dup_resp = client.post(
                "/api/twins/onboard",
                data={"subject_name": "Maya Test"},
                files={"video": ("maya_raw.mp4", fh, "video/mp4")},
                headers=headers,
            )
        assert dup_resp.status_code == 409

        listing = client.get("/api/twins", headers=headers)
        assert listing.status_code == 200
        assert any(t["id"] == "maya-test" for t in listing.json()["twins"])

        # 4. Headerless MediaRecorder-style streamed WebM (no container duration metadata) succeeds
        streamed_webm = tmp_path / "browser_streamed.webm"
        raw_webm = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=320x240:rate=25:duration=6",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=220:sample_rate=48000:duration=6",
                "-c:v",
                "libvpx",
                "-c:a",
                "libopus",
                "-f",
                "webm",
                "pipe:1",
            ],
            check=True,
            capture_output=True,
        ).stdout
        streamed_webm.write_bytes(raw_webm)

        spoken_text["value"] = (
            "I, WebM User, consent to the creation of a digital twin replica of my voice."
        )
        with streamed_webm.open("rb") as fh:
            webm_resp = client.post(
                "/api/twins/onboard",
                data={"subject_name": "WebM User"},
                files={"video": ("recording.webm", fh, "video/webm")},
                headers=headers,
            )
        assert webm_resp.status_code == 200, webm_resp.text
        webm_twin = webm_resp.json()["twin"]
        assert webm_twin["id"] == "webm-user"
        assert webm_twin["total_duration_sec"] > 5.0
        assert (twins_root / "webm-user" / "twin_portrait.png").exists()


@pytest.mark.asyncio
async def test_multiroom_avatar_worker_isolation_cap_and_crash_cleanup(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("AVATAR_ENGINE", "loop_preview")
    monkeypatch.setenv("AVATAR_MAX_SESSIONS", "2")
    monkeypatch.setenv("AVATAR_LISTEN_VIDEO", str(tmp_path / "missing_l.mp4"))
    monkeypatch.setenv("AVATAR_SPEAK_VIDEO", str(tmp_path / "missing_s.mp4"))
    monkeypatch.setenv("TWINS_DIR", str(tmp_path / "empty_twins"))

    worker_mod._STATE.update(
        {"settings": None, "backends": {}, "render_lock": None, "sessions": {}, "sessions_lock": None}
    )

    buf_a = worker_mod.get_or_create_room_buffer("room-a")
    buf_b = worker_mod.get_or_create_room_buffer("room-b")
    assert buf_a is not buf_b

    config = uvicorn.Config(worker_mod.app, host="127.0.0.1", port=18003, log_level="error")
    server = uvicorn.Server(config)
    srv_task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.02)

    out_a = AvatarAudioOutput(worker_ws_url="ws://127.0.0.1:18003/ws/room-a", sample_rate=24000)
    out_b = AvatarAudioOutput(worker_ws_url="ws://127.0.0.1:18003/ws/room-b", sample_rate=24000)
    try:
        from livekit import rtc

        frame = rtc.AudioFrame(
            data=b"\x15\x00" * 960,
            sample_rate=24000,
            num_channels=1,
            samples_per_channel=960,
        )
        await out_a.capture_frame(frame)
        out_b.flush()

        sessions = worker_mod._STATE["sessions"]  # type: ignore[assignment]
        for _ in range(30):
            if len(buf_a._pcm_buf) > 0:
                break
            await asyncio.sleep(0.05)

        assert "room-a" in sessions
        assert "room-b" in sessions
        assert sessions["room-a"].renderer is not sessions["room-b"].renderer

        _, speaking_a = await buf_a.pop_video_slice()
        _, speaking_b = await buf_b.pop_video_slice()
        assert speaking_a is True
        assert speaking_b is False

        # Session #3 exceeds AVATAR_MAX_SESSIONS=2 -> 429 Too Many Requests
        with pytest.raises(Exception) as exc_info:
            worker_mod.get_or_create_room_buffer("room-c")
        assert getattr(exc_info.value, "status_code", None) == 429

        # Crash inside LiveKitAvatarPublisher.run must still release its session slot in finally
        async def _boom_connect(*_args, **_kwargs):
            raise RuntimeError("LiveKit SFU unreachable")

        monkeypatch.setattr(sessions["room-a"].publisher, "_mint_token", lambda _r: "jwt")
        monkeypatch.setattr(
            "services.avatar_worker.worker.rtc.Room.connect", _boom_connect
        )
        with pytest.raises(RuntimeError, match="LiveKit SFU unreachable"):
            await sessions["room-a"].publisher.run("room-a", sessions=sessions)

        assert "room-a" not in sessions
        # Slot freed -> room-c succeeds now!
        worker_mod.get_or_create_room_buffer("room-c")
        assert "room-c" in sessions
    finally:
        await out_a.aclose()
        await out_b.aclose()
        server.should_exit = True
        await srv_task
        worker_mod._STATE.update(
            {"settings": None, "backends": {}, "render_lock": None, "sessions": {}, "sessions_lock": None}
        )


def test_consent_fuzzy_indian_name_and_multiphase_onboard_with_hindi(
    tmp_path: Path, monkeypatch
) -> None:
    from scripts.prepare_twin_assets import verify_consent_transcript

    # Handles slight Deepgram phonetic variations cleanly while rejecting wrong names
    verify_consent_transcript(
        "I, Sorabh, consent to the creation of a digital twin replica of my voice and likeliness.",
        "Saurabh Sharma",
    )
    with pytest.raises(ValueError, match="subject name"):
        verify_consent_transcript(
            "I, Rahul, consent to the creation of a digital twin of my voice.",
            "Saurabh Sharma",
        )

    consent_mp4 = tmp_path / "phase1.mp4"
    speech_mp4 = tmp_path / "phase2.mp4"
    pose_muted_mp4 = tmp_path / "phase3_silent.mp4"
    _make_test_mp4(consent_mp4, duration=3)
    _make_test_mp4(speech_mp4, duration=10)
    # Build silent pose clip WITHOUT audio stream to verify browser phase-3 stitching handles muted video!
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25:duration=3",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(pose_muted_mp4),
        ],
        check=True,
        capture_output=True,
    )

    twins_root = tmp_path / "twins_multi"
    monkeypatch.setenv("TWINS_DIR", str(twins_root))
    monkeypatch.setenv("CONTROL_API_TOKEN", "ctrl-secret")
    monkeypatch.setenv("REQUIRE_CONSENT_VERIFICATION", "true")
    monkeypatch.setattr(
        "scripts.prepare_twin_assets.transcribe_consent_audio",
        lambda _w, _s: "I, Rohan, consent to the creation of a digital twin of my voice and likeness.",
    )

    headers = {"X-Control-Token": "ctrl-secret", "X-Authenticated-User": "owner-rohan"}
    with (
        TestClient(control_app) as client,
        consent_mp4.open("rb") as f1,
        speech_mp4.open("rb") as f2,
        pose_muted_mp4.open("rb") as f3,
    ):
        resp = client.post(
            "/api/twins/onboard",
            data={"subject_name": "Rohan Verma"},
            files={
                "video": ("phase1.mp4", f1, "video/mp4"),
                "speech_video": ("phase2.mp4", f2, "video/mp4"),
                "pose_video": ("phase3.mp4", f3, "video/mp4"),
            },
            headers=headers,
        )
    assert resp.status_code == 200, resp.text
    twin = resp.json()["twin"]
    assert twin["id"] == "rohan-verma"
    assert (twins_root / "rohan-verma" / "twin_voice_24k.wav").exists()
    assert (twins_root / "rohan-verma" / "twin_voice_hi_24k.wav").exists()
