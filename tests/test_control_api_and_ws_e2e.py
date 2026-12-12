"""End-to-end tests for Control API auth/CORS/rooms and WebSocket AvatarAudioOutput."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import jwt
import pytest
import uvicorn
from fastapi.testclient import TestClient
from livekit import rtc

import services.avatar_worker.worker as worker_mod
from agent.avatar_output import AvatarAudioOutput
from services.control_api.app import app as control_app
from services.control_api.app import create_app


def test_control_api_auth_cors_and_unique_server_identities(tmp_path: Path, monkeypatch) -> None:
    twin_dir = tmp_path / "alex"
    twin_dir.mkdir(parents=True)
    (twin_dir / "twin_manifest.json").write_text(
        json.dumps({"subject_name": "Alex", "fps": 25}),
        encoding="utf-8",
    )
    monkeypatch.setenv("TWINS_DIR", str(tmp_path))
    monkeypatch.setenv("LIVEKIT_API_KEY", "testkey")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "super_secret_32_characters_long_key")

    # Fail closed when CONTROL_API_TOKEN is unconfigured (explicitly override any local .env)
    monkeypatch.setenv("CONTROL_API_TOKEN", "")
    with TestClient(control_app) as client:
        assert client.post("/api/token", json={}).status_code == 503

    monkeypatch.setenv("CONTROL_API_TOKEN", "secret-ctrl-token")
    called: list[tuple[str, str, str]] = []

    def _fake_attendee(_settings, meeting_url: str, room_name: str, twin_id: str = "default"):
        called.append((meeting_url, room_name, twin_id))
        return {"id": "bot-xyz", "state": "joining"}

    monkeypatch.setattr("services.control_api.app.launch_attendee_bot", _fake_attendee)

    headers = {"X-Control-Token": "secret-ctrl-token"}
    with TestClient(control_app) as client:
        # Unauthenticated / wrong-token requests must be rejected
        assert client.get("/api/twins").status_code == 401
        assert client.post("/api/token", json={}, headers={"X-Control-Token": "wrong"}).status_code == 401

        twins_resp = client.get("/api/twins", headers=headers)
        assert twins_resp.status_code == 200
        assert twins_resp.json()["twins"][0]["id"] == "alex"

        # Two Quick Join calls without room generate two distinct rooms & server-only identities
        # Attempted client identity spoofing ('twin-avatar-worker') is ignored
        tok1 = client.post(
            "/api/token",
            json={"identity": "twin-avatar-worker", "name": "User One", "user_id": "alice-1"},
            headers=headers,
        )
        tok2 = client.post("/api/token", json={"name": "User Two"}, headers=headers)
        assert tok1.status_code == 200 and tok2.status_code == 200
        d1, d2 = tok1.json(), tok2.json()
        assert d1["room"].startswith("twin-")
        assert d2["room"].startswith("twin-")
        assert d1["room"] != d2["room"]
        assert d1["identity"].startswith("caller-")
        assert d1["identity"] != "twin-avatar-worker"

        claims1 = jwt.decode(
            d1["token"], "super_secret_32_characters_long_key", algorithms=["HS256"]
        )
        assert claims1["roomConfig"]["agents"] == [{"agentName": "liveai-human-twin"}]
        assert json.loads(claims1["metadata"]) == {"twin_id": "default", "user_id": "alice-1"}

        # Meeting dispatch auto-generates room if omitted too
        join_resp = client.post(
            "/api/meetings/join",
            json={"meeting_url": "https://meet.google.com/abc-defg-hij", "twin_id": "alex"},
            headers=headers,
        )
        assert join_resp.status_code == 200
        assert join_resp.json()["room"].startswith("twin-")
        assert called[0][0] == "https://meet.google.com/abc-defg-hij"
        assert called[0][1] == join_resp.json()["room"]
        assert called[0][2] == "alex"

    # Explicit CORS origins reject untrusted origins
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "https://app.example.com")
    scoped_app = create_app()
    with TestClient(scoped_app) as client:
        ok_cors = client.options(
            "/api/token",
            headers={
                "Origin": "https://app.example.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert ok_cors.headers.get("access-control-allow-origin") == "https://app.example.com"
        bad_cors = client.options(
            "/api/token",
            headers={
                "Origin": "https://evil.example.net",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert "access-control-allow-origin" not in bad_cors.headers


@pytest.mark.asyncio
async def test_avatar_audio_output_real_websocket_roundtrip_and_barge_in(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("AVATAR_LISTEN_VIDEO", str(tmp_path / "none_l.mp4"))
    monkeypatch.setenv("AVATAR_SPEAK_VIDEO", str(tmp_path / "none_s.mp4"))
    monkeypatch.setenv("TWINS_DIR", str(tmp_path / "empty_twins"))
    worker_mod._STATE.update(
        {"settings": None, "backends": {}, "render_lock": None, "sessions": {}, "sessions_lock": None}
    )

    # Pre-register room session (WS endpoint must NOT auto-create missing rooms)
    av_buf = worker_mod.get_or_create_room_buffer("test-room")

    config = uvicorn.Config(worker_mod.app, host="127.0.0.1", port=18002, log_level="error")
    server = uvicorn.Server(config)
    srv_task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.02)

    output = AvatarAudioOutput(
        worker_ws_url="ws://127.0.0.1:18002/ws/test-room", sample_rate=24000
    )
    try:
        frame = rtc.AudioFrame(
            data=b"\x10\x00" * 960,  # 40 ms @ 24 kHz mono
            sample_rate=24000,
            num_channels=1,
            samples_per_channel=960,
        )
        await output.capture_frame(frame)
        for _ in range(30):
            if len(av_buf._pcm_buf) > 0:
                break
            await asyncio.sleep(0.02)

        pcm_slice, speaking = await av_buf.pop_video_slice()
        assert speaking is True
        assert len(pcm_slice) == 1920

        # Queue another frame then verify barge-in clear_buffer clears remote WS buffer & marks interrupted
        await output.capture_frame(frame)
        await asyncio.sleep(0.1)
        output.clear_buffer()
        ev = await asyncio.wait_for(output.wait_for_playout(), timeout=0.5)
        assert ev.interrupted is True
        await asyncio.sleep(0.1)

        _, speaking_after = await av_buf.pop_video_slice()
        assert speaking_after is False

        # Connecting WebSocket to an unknown room must fail without creating a session slot
        import websockets

        with pytest.raises(websockets.exceptions.WebSocketException):
            async with websockets.connect("ws://127.0.0.1:18002/ws/unknown-room") as ws:
                await ws.recv()
        assert "unknown-room" not in worker_mod._STATE["sessions"]  # type: ignore[operator]
    finally:
        await output.aclose()
        server.should_exit = True
        await srv_task
        worker_mod._STATE.update(
            {"settings": None, "backends": {}, "render_lock": None, "sessions": {}, "sessions_lock": None}
        )


def test_control_api_twin_portrait_and_delete(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TWINS_DIR", str(tmp_path))
    monkeypatch.setenv("CONTROL_API_TOKEN", "secret-ctrl-token")
    for twin_id in ("default", "maya"):
        (tmp_path / twin_id).mkdir()
        (tmp_path / twin_id / "twin_manifest.json").write_text("{}", encoding="utf-8")
        (tmp_path / twin_id / "twin_portrait.png").write_bytes(b"\x89PNG-fake")
    (tmp_path / "no-manifest").mkdir()
    headers = {"X-Control-Token": "secret-ctrl-token"}

    with TestClient(control_app) as client:
        assert client.get("/api/twins/maya/portrait").status_code == 401
        assert client.delete("/api/twins/maya").status_code == 401

        portrait = client.get("/api/twins/maya/portrait", headers=headers)
        assert portrait.status_code == 200
        assert portrait.headers["content-type"] == "image/png"
        assert portrait.content == b"\x89PNG-fake"

        assert client.delete("/api/twins/default", headers=headers).status_code == 400
        assert client.delete("/api/twins/no-manifest", headers=headers).status_code == 404
        # Non-canonical ids never resolve to another twin's folder.
        assert client.delete("/api/twins/Maya", headers=headers).status_code == 404
        assert client.delete("/api/twins/..%2Fmaya", headers=headers).status_code == 404

        assert client.delete("/api/twins/maya", headers=headers).json() == {"deleted": "maya"}
        assert not (tmp_path / "maya").exists()
        assert (tmp_path / "default").exists() and (tmp_path / "no-manifest").exists()
        assert client.get("/api/twins/maya/portrait", headers=headers).status_code == 404
