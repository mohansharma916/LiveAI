"""Control API exposing LiveKit token minting, verified twin onboarding, and Meet invites."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import json
import logging
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import httpx
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from agent.config import Settings, load_settings
from agent.twin_registry import sanitize_twin_id
from integrations.meeting_bot import (
    launch_attendee_bot,
    launch_recall_bot,
    mint_livekit_token,
)
from scripts.prepare_twin_assets import (
    prepare_twin_assets,
    probe_video,
    verify_spoken_consent_from_video,
)


def create_app() -> FastAPI:
    """Create the Control API app with explicit CORS origins loaded from settings."""
    init_settings = load_settings()
    origins = [o.strip() for o in init_settings.cors_allow_origins.split(",") if o.strip()]
    application = FastAPI(title="Live AI Human Control API", version="0.3.0")
    application.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Control-Token", "X-Authenticated-User"],
    )
    return application


app = create_app()
logger = logging.getLogger(__name__)


def require_control_auth(request: Request) -> str:
    """Authenticate caller using configured CONTROL_API_TOKEN (Bearer or X-Control-Token)."""
    settings = load_settings()
    expected = settings.control_api_token
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="CONTROL_API_TOKEN is not configured on the server.",
        )

    provided = request.headers.get("x-control-token", "").strip()
    if not provided:
        auth_header = request.headers.get("authorization", "").strip()
        if auth_header.lower().startswith("bearer "):
            provided = auth_header[7:].strip()

    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing control API token.")

    actor = request.headers.get("x-authenticated-user", "").strip()
    if actor:
        return actor[:80]
    token_fp = hashlib.sha256(provided.encode("utf-8")).hexdigest()[:12]
    return f"token:{token_fp}"


class TokenRequest(BaseModel):
    """Request to mint a LiveKit caller JWT (identity is always server-assigned)."""

    room: str | None = Field(default=None)
    name: str = Field(default="Caller", min_length=1)
    twin_id: str = Field(default="default", min_length=1)
    user_id: str | None = Field(default=None)


class JoinMeetingRequest(BaseModel):
    """Request to dispatch the AI Twin bot into Google Meet, Zoom, or Microsoft Teams."""

    meeting_url: str = Field(..., min_length=8)
    room: str | None = Field(default=None)
    twin_id: str = Field(default="default", min_length=1)
    provider: Literal["attendee", "recall"] | None = None


def _resolve_split_times(
    duration: float, consent_end: float | None, speech_end: float | None
) -> tuple[float, float]:
    """Use explicit splits (safely clamped within real container duration) or proportional splits."""
    if consent_end is not None and speech_end is not None:
        safe_c = round(min(max(1.0, consent_end), max(1.5, duration - 2.2)), 2)
        safe_s = round(min(max(safe_c + 1.0, speech_end), max(safe_c + 1.0, duration - 1.0)), 2)
        return safe_c, safe_s
    if duration >= 80.0:
        return 15.0, 75.0
    if duration < 5.0:
        raise ValueError("Recording must be at least 5 seconds long with audio.")
    c_end = round(min(15.0, duration * 0.4), 2)
    s_end = round(min(duration - 1.2, max(c_end + 1.0, duration * 0.72)), 2)
    return c_end, s_end


def _stitch_phase_clips(
    clip_paths: list[tuple[Path, bool]],
    out_path: Path,
    *,
    width: int,
    height: int,
    fps: int,
) -> Path:
    """Concatenate multi-step recorded phase clips into one uniform MP4 with audio."""
    cmd = ["ffmpeg", "-y"]
    filters: list[str] = []
    concat_inputs: list[str] = []
    for idx, (clip_path, has_audio) in enumerate(clip_paths):
        cmd.extend(["-i", str(clip_path)])
        filters.append(
            f"[{idx}:v]fps={fps},scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1[v{idx}]"
        )
        if has_audio:
            filters.append(f"[{idx}:a]aresample=24000,aformat=channel_layouts=mono[a{idx}]")
        else:
            dur, _ = probe_video(clip_path)
            filters.append(
                f"anullsrc=channel_layout=mono:sample_rate=24000:d={dur:.3f}[a{idx}]"
            )
        concat_inputs.append(f"[v{idx}][a{idx}]")

    n = len(clip_paths)
    filters.append(f"{''.join(concat_inputs)}concat=n={n}:v=1:a=1[outv][outa]")
    cmd.extend(
        [
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[outv]",
            "-map",
            "[outa]",
            "-c:v",
            "libx264",
            "-crf",
            "16",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(out_path),
        ]
    )
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Failed stitching recorded phases: {proc.stderr[-500:]}")
    return out_path


async def _probe_http(url: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            resp = await client.get(url)
            return "ok" if resp.status_code < 500 else f"http_{resp.status_code}"
    except httpx.HTTPError:
        return "unreachable"


@app.get("/api/health")
async def get_health() -> dict[str, object]:
    """Probe local TTS, Avatar Worker, Qdrant, and LiveKit endpoints."""
    settings: Settings = load_settings()
    tts_status, avatar_status, qdrant_status = await asyncio.gather(
        _probe_http(f"{settings.tts_server_url.rstrip('/')}/health"),
        _probe_http(f"{settings.avatar_worker_url.rstrip('/')}/health"),
        _probe_http(f"http://{settings.qdrant_host}:{settings.qdrant_port}/healthz"),
    )
    lk_http = settings.livekit_url.replace("ws://", "http://").replace("wss://", "https://")
    livekit_status = await _probe_http(lk_http)
    return {
        "status": "ok",
        "twin_name": settings.twin_display_name,
        "services": {
            "tts_server": tts_status,
            "avatar_worker": avatar_status,
            "qdrant": qdrant_status,
            "livekit": livekit_status,
        },
    }


@app.get("/api/twins")
async def list_twins(_actor: Annotated[str, Depends(require_control_auth)]) -> dict[str, object]:
    """List preprocessed Digital Twin manifests found under twins_dir."""
    settings = load_settings()
    twins: list[dict[str, object]] = []
    if settings.twins_dir.exists():
        for manifest_path in sorted(settings.twins_dir.glob("*/twin_manifest.json")):
            try:
                data = json.loads(manifest_path.read_text(encoding="utf-8"))
                data["id"] = manifest_path.parent.name
                twins.append(data)
            except (OSError, json.JSONDecodeError):
                continue
    return {"twins": twins}


def _existing_twin_dir(twin_id: str) -> Path:
    """Resolve an onboarded twin folder; only canonical ids with a manifest can be targeted."""
    safe_id = sanitize_twin_id(twin_id)
    twin_dir = load_settings().twins_dir / safe_id
    if safe_id != twin_id or not (twin_dir / "twin_manifest.json").is_file():
        raise HTTPException(status_code=404, detail=f"Twin '{twin_id}' not found.")
    return twin_dir


@app.get("/api/twins/{twin_id}/portrait")
async def get_twin_portrait(
    twin_id: str,
    _actor: Annotated[str, Depends(require_control_auth)],
) -> FileResponse:
    """Serve the twin's neutral portrait so the idle stage can preview it before joining."""
    portrait = _existing_twin_dir(twin_id) / "twin_portrait.png"
    if not portrait.is_file():
        raise HTTPException(status_code=404, detail=f"Twin '{twin_id}' has no portrait.")
    return FileResponse(portrait, media_type="image/png")


@app.delete("/api/twins/{twin_id}")
async def delete_twin(
    twin_id: str,
    actor: Annotated[str, Depends(require_control_auth)],
) -> dict[str, str]:
    """Delete an onboarded twin's folder (voice, video, consent clip); the default twin is kept."""
    if twin_id == "default":
        raise HTTPException(status_code=400, detail="The default demo twin cannot be deleted.")
    twin_dir = _existing_twin_dir(twin_id)
    await asyncio.to_thread(shutil.rmtree, twin_dir)
    logger.info("Twin %s deleted by %s", twin_id, actor)
    return {"deleted": twin_id}


@app.post("/api/twins/onboard")
async def onboard_twin(
    actor: Annotated[str, Depends(require_control_auth)],
    subject_name: Annotated[str, Form()],
    video: Annotated[UploadFile, File()],
    speech_video: Annotated[UploadFile | None, File()] = None,
    pose_video: Annotated[UploadFile | None, File()] = None,
    consent_end: Annotated[float | None, Form()] = None,
    speech_end: Annotated[float | None, Form()] = None,
    hindi_start: Annotated[float | None, Form()] = None,
) -> dict[str, object]:
    """Preprocess an uploaded or browser-recorded consent video (single or per-phase) after verification."""
    settings = load_settings()
    twin_id = sanitize_twin_id(subject_name)
    out_dir = settings.twins_dir / twin_id
    if (out_dir / "twin_manifest.json").exists():
        raise HTTPException(
            status_code=409,
            detail=f"Twin '{twin_id}' already exists; choose a new display name.",
        )

    with tempfile.TemporaryDirectory(prefix="liveai_onboard_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        raw_bytes = await video.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="Uploaded video file is empty.")
        suffix = Path(video.filename or "recording.webm").suffix or ".webm"
        primary_path = tmp_dir / f"phase1{suffix}"
        primary_path.write_bytes(raw_bytes)

        speech_bytes = await speech_video.read() if speech_video is not None else b""
        pose_bytes = await pose_video.read() if pose_video is not None else b""

        try:
            raw_path = primary_path
            h_start = hindi_start
            if speech_bytes or pose_bytes:
                d_primary, a_primary = await asyncio.to_thread(probe_video, primary_path)
                if not a_primary:
                    raise ValueError("Phase 1 recording must contain your spoken consent audio.")
                clips: list[tuple[Path, bool]] = [(primary_path, a_primary)]

                if speech_bytes:
                    sp_suf = Path(speech_video.filename or "speech.webm").suffix or ".webm"  # type: ignore[union-attr]
                    sp_path = tmp_dir / f"phase2{sp_suf}"
                    sp_path.write_bytes(speech_bytes)
                    d_sp, a_sp = await asyncio.to_thread(probe_video, sp_path)
                    clips.append((sp_path, a_sp))
                    consent_end = round(d_primary, 2)
                    speech_end = round(d_primary + d_sp, 2)
                    if h_start is None and d_sp >= 8.0:
                        h_start = round(d_primary + d_sp * 0.5, 2)
                else:
                    if consent_end is None:
                        consent_end = round(min(15.0, d_primary * 0.4), 2)
                    speech_end = round(d_primary, 2)
                    if h_start is None and (speech_end - consent_end) >= 8.0:
                        h_start = round(consent_end + (speech_end - consent_end) * 0.5, 2)

                if pose_bytes:
                    ps_suf = Path(pose_video.filename or "pose.webm").suffix or ".webm"  # type: ignore[union-attr]
                    ps_path = tmp_dir / f"phase3{ps_suf}"
                    ps_path.write_bytes(pose_bytes)
                    _, a_ps = await asyncio.to_thread(probe_video, ps_path)
                    clips.append((ps_path, a_ps))

                raw_path = await asyncio.to_thread(
                    _stitch_phase_clips,
                    clips,
                    tmp_dir / "stitched.mp4",
                    width=settings.avatar_width,
                    height=settings.avatar_height,
                    fps=settings.avatar_fps,
                )

            duration, has_audio = await asyncio.to_thread(probe_video, raw_path)
            if not has_audio:
                raise ValueError("Uploaded video must contain a spoken audio track.")
            c_end, s_end = _resolve_split_times(duration, consent_end, speech_end)
            if h_start is None and (s_end - c_end) >= 10.0:
                h_start = round(c_end + (s_end - c_end) * 0.5, 2)

            transcript = ""
            consent_verified = False
            if settings.require_consent_verification:
                consent_window_sec = round(min(duration, max(c_end, 15.0)), 2)
                transcript = await asyncio.to_thread(
                    verify_spoken_consent_from_video,
                    raw_path,
                    consent_window_sec,
                    subject_name.strip(),
                    settings,
                )
                consent_verified = True

            manifest = await asyncio.to_thread(
                prepare_twin_assets,
                input_video=raw_path,
                output_dir=out_dir,
                subject_name=subject_name.strip(),
                consent_end=c_end,
                speech_end=s_end,
                hindi_start=h_start,
                fps=settings.avatar_fps,
                width=settings.avatar_width,
                height=settings.avatar_height,
                consent_verified=consent_verified,
                consent_transcript=transcript,
                uploaded_by=actor,
            )
        except httpx.HTTPError as exc:
            logger.exception("Consent STT request failed for %s", twin_id)
            raise HTTPException(status_code=502, detail=f"Consent STT failed: {exc}") from exc
        except (ValueError, RuntimeError, OSError, KeyError, json.JSONDecodeError) as exc:
            logger.warning("Twin onboarding failed for %s: %s", twin_id, exc)
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    result = asdict(manifest)
    result["id"] = twin_id
    return {"twin": result}


@app.post("/api/token")
async def create_token(
    req: TokenRequest,
    _actor: Annotated[str, Depends(require_control_auth)],
) -> dict[str, str]:
    """Mint a server-identity LiveKit JWT embedding twin_id, optional user_id, and agent dispatch."""
    settings = load_settings()
    twin_id = sanitize_twin_id(req.twin_id)
    room_name = (req.room or "").strip() or f"twin-{uuid4().hex[:8]}"
    server_identity = f"caller-{uuid4().hex[:10]}"

    meta: dict[str, str] = {"twin_id": twin_id}
    if req.user_id and req.user_id.strip():
        meta["user_id"] = req.user_id.strip()[:80]

    token = mint_livekit_token(
        settings,
        room_name=room_name,
        identity=server_identity,
        display_name=req.name.strip(),
        metadata=json.dumps(meta),
        agent_name=settings.livekit_agent_name,
    )
    return {
        "url": settings.livekit_public_url,
        "room": room_name,
        "identity": server_identity,
        "twin_id": twin_id,
        "token": token,
    }


@app.post("/api/meetings/join")
async def join_meeting(
    req: JoinMeetingRequest,
    _actor: Annotated[str, Depends(require_control_auth)],
) -> dict[str, object]:
    """Send the AI Twin bot into a Google Meet, Zoom, or Teams meeting using a unique room."""
    settings = load_settings()
    provider = req.provider or settings.meeting_bot_provider
    twin_id = sanitize_twin_id(req.twin_id)
    room_name = (req.room or "").strip() or f"twin-{uuid4().hex[:8]}"
    try:
        result = (
            launch_attendee_bot(settings, req.meeting_url, room_name, twin_id=twin_id)
            if provider == "attendee"
            else launch_recall_bot(settings, req.meeting_url, room_name, twin_id=twin_id)
        )
        return {"provider": provider, "room": room_name, "twin_id": twin_id, "result": result}
    except (ValueError, httpx.HTTPError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8004)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port)
