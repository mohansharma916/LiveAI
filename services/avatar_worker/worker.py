"""Multi-room synchronized LiveKit Video + Audio Avatar Worker with isolated per-session state."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import time
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from livekit import api, rtc
from pydantic import BaseModel, Field

import numpy as np

from agent.config import Settings, load_settings
from agent.twin_registry import resolve_twin_profile, sanitize_twin_id
from services.avatar_worker.engines import (
    AvatarRenderer,
    FlashHeadSharedModel,
    create_avatar_renderer,
)

logger = logging.getLogger("avatar_worker")


class SyncedAVBuffer:
    """Locks incoming PCM speech bytes and rendered video frames to a shared monotonic clock."""

    def __init__(self, sample_rate: int, fps: int, on_clear=None) -> None:
        self.sample_rate = sample_rate
        self.fps = fps
        self.bytes_per_video_frame = (sample_rate // fps) * 2  # mono s16le
        self._pcm_buf = bytearray()
        self._speaking_active = False
        self._flush_requested = False
        self._on_clear = on_clear
        self._lock = asyncio.Lock()
        self._generation = 0
        self._work_event = asyncio.Event()

    @property
    def generation(self) -> int:
        """Monotonic utterance generation incremented on barge-in clear."""
        return self._generation

    def has_pending_input(self) -> bool:
        """Return True when queued PCM or a pending flush remains to be rendered."""
        return bool(self._pcm_buf) or self._flush_requested

    async def wait_for_input(self) -> None:
        """Suspend until audio bytes or flush arrives."""
        await self._work_event.wait()

    async def push_pcm(self, chunk: bytes) -> None:
        async with self._lock:
            self._pcm_buf.extend(chunk)
            self._speaking_active = True
            self._flush_requested = False
            self._work_event.set()

    async def mark_flush(self) -> None:
        async with self._lock:
            self._flush_requested = True
            self._speaking_active = len(self._pcm_buf) > 0
            self._work_event.set()

    async def clear(self) -> None:
        async with self._lock:
            self._generation += 1
            self._pcm_buf.clear()
            self._speaking_active = False
            self._flush_requested = False
            self._work_event.clear()
            if self._on_clear is not None:
                self._on_clear()

    async def pop_step_slice(self) -> tuple[bytes, bool, bool]:
        """Return (pcm_slice_for_one_frame, is_speaking, just_flushed)."""
        async with self._lock:
            if len(self._pcm_buf) >= self.bytes_per_video_frame:
                pcm_slice = bytes(self._pcm_buf[: self.bytes_per_video_frame])
                del self._pcm_buf[: self.bytes_per_video_frame]
                flushed_now = len(self._pcm_buf) == 0 and self._flush_requested
                if flushed_now:
                    self._flush_requested = False
                if not self._pcm_buf and not self._flush_requested:
                    self._work_event.clear()
                return pcm_slice, True, flushed_now
            if self._pcm_buf:
                padded = bytes(self._pcm_buf) + b"\x00" * (
                    self.bytes_per_video_frame - len(self._pcm_buf)
                )
                self._pcm_buf.clear()
                self._speaking_active = False
                flushed_now = self._flush_requested
                self._flush_requested = False
                self._work_event.clear()
                return padded, True, flushed_now
            self._speaking_active = False
            flushed_now = self._flush_requested
            self._flush_requested = False
            self._work_event.clear()
            return b"\x00" * self.bytes_per_video_frame, False, flushed_now

    async def pop_video_slice(self) -> tuple[bytes, bool]:
        """Return (pcm_slice_for_one_frame, is_speaking)."""
        pcm_slice, speaking, _ = await self.pop_step_slice()
        return pcm_slice, speaking


class LiveKitAvatarPublisher:
    """Publishes synced LocalVideoTrack + LocalAudioTrack into a LiveKit room."""

    def __init__(
        self,
        settings: Settings,
        renderer: AvatarRenderer,
        buffer: SyncedAVBuffer,
        render_lock: asyncio.Lock,
    ) -> None:
        self._settings = settings
        self._renderer = renderer
        self._buffer = buffer
        self._render_lock = render_lock
        self._room: rtc.Room | None = None
        self._running = True
        self._connecting = False

    def _mint_token(self, room_name: str) -> str:
        token = (
            api.AccessToken(self._settings.livekit_api_key, self._settings.livekit_api_secret)
            .with_identity(self._settings.avatar_worker_identity)
            .with_name(self._settings.twin_display_name)
            .with_grants(
                api.VideoGrants(
                    room_join=True,
                    room=room_name,
                    can_publish=True,
                    can_subscribe=False,
                )
            )
        )
        return token.to_jwt()

    def _render_slice(
        self, pcm_slice: bytes, speaking: bool, flushed: bool
    ) -> list[tuple[bytes, bytes]]:
        consume_fn = getattr(self._renderer, "consume_step", None)
        if callable(consume_fn):
            return consume_fn(
                pcm_slice,
                self._settings.tts_sample_rate,
                speaking=speaking,
                flushed=flushed,
            )
        rgb, synced = self._renderer.step(
            pcm_slice,
            self._settings.tts_sample_rate,
            speaking=speaking,
            flushed=flushed,
        )
        return [(rgb, synced)] if speaking else []

    async def run(
        self,
        room_name: str,
        *,
        sessions: dict[str, AvatarRoomSession] | None = None,
    ) -> None:
        """Connect to LiveKit room and stream off-thread rendered A/V frames until stopped."""
        self._room = rtc.Room()
        try:
            if not self._running:
                return
            jwt = self._mint_token(room_name)
            self._connecting = True
            try:
                await self._room.connect(self._settings.livekit_url, jwt)
            finally:
                self._connecting = False
            if not self._running:
                return
            logger.info("Avatar worker connected to LiveKit room=%s", room_name)

            video_source = rtc.VideoSource(self._renderer.width, self._renderer.height)
            video_track = rtc.LocalVideoTrack.create_video_track("twin-video", video_source)
            await self._room.local_participant.publish_track(
                video_track,
                rtc.TrackPublishOptions(
                    source=rtc.TrackSource.SOURCE_CAMERA,
                    simulcast=False,
                    video_encoding=rtc.VideoEncoding(
                        max_framerate=self._renderer.fps,
                        max_bitrate=int(os.getenv("AVATAR_MAX_BITRATE", "3500000")),
                    ),
                ),
            )

            audio_source = rtc.AudioSource(self._settings.tts_sample_rate, 1, queue_size_ms=2000)
            audio_track = rtc.LocalAudioTrack.create_audio_track("twin-audio", audio_source)
            await self._room.local_participant.publish_track(
                audio_track,
                rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE),
            )

            if not self._running:
                return
            frame_interval = 1.0 / self._renderer.fps
            samples_per_frame = self._settings.tts_sample_rate // self._renderer.fps
            # Pre-seed 2 time-aligned A/V idle pairs so WebRTC AudioSource starts synchronized with VideoSource.
            silent_cushion = b"\x00" * (samples_per_frame * 2)
            for _ in range(2):
                seed_rgb = self._renderer.next_idle_frame()
                video_source.capture_frame(
                    rtc.VideoFrame(
                        self._renderer.width,
                        self._renderer.height,
                        rtc.VideoBufferType.RGB24,
                        seed_rgb,
                    )
                )
                await audio_source.capture_frame(
                    rtc.AudioFrame(
                        data=silent_cushion,
                        sample_rate=self._settings.tts_sample_rate,
                        num_channels=1,
                        samples_per_channel=samples_per_frame,
                    )
                )

            ready_av: deque[tuple[bytes, bytes]] = deque()
            queue_gen = self._buffer.generation

            async def _render_producer() -> None:
                nonlocal queue_gen
                drain_tail_fn = getattr(self._renderer, "drain_pending_tail", None)
                while self._running:
                    if not self._buffer.has_pending_input():
                        try:
                            await asyncio.wait_for(self._buffer.wait_for_input(), timeout=0.55)
                        except TimeoutError:
                            if callable(drain_tail_fn):
                                tail_gen = self._buffer.generation
                                async with self._render_lock:
                                    tail_batch = await asyncio.to_thread(drain_tail_fn)
                                if self._buffer.generation == tail_gen and tail_batch:
                                    if tail_gen != queue_gen:
                                        ready_av.clear()
                                        queue_gen = tail_gen
                                    ready_av.extend(tail_batch)
                            continue
                    gen = self._buffer.generation
                    if gen != queue_gen:
                        ready_av.clear()
                        queue_gen = gen
                    pcm_slice, speaking, flushed = await self._buffer.pop_step_slice()
                    if not speaking and not flushed:
                        continue

                    async with self._render_lock:
                        batch = await asyncio.to_thread(
                            self._render_slice, pcm_slice, speaking, flushed
                        )

                    if self._buffer.generation == gen and batch:
                        if gen != queue_gen:
                            ready_av.clear()
                            queue_gen = gen
                        ready_av.extend(batch)

            producer_task = asyncio.create_task(_render_producer())
            next_tick = time.monotonic()
            started_at = next_tick
            saw_caller = False
            empty_since: float | None = None
            last_speak_rgb: np.ndarray | None = None
            idle_blend_remaining = 0
            fade_steps = 4

            try:
                while (
                    self._running
                    and self._room.connection_state == rtc.ConnectionState.CONN_CONNECTED
                ):
                    now = time.monotonic()
                    active_callers = [
                        p
                        for p in self._room.remote_participants.values()
                        if p.kind != rtc.ParticipantKind.PARTICIPANT_KIND_AGENT
                        and not p.identity.startswith("agent-")
                    ]
                    if active_callers:
                        saw_caller = True
                        empty_since = None
                    else:
                        if empty_since is None:
                            empty_since = now
                        if (saw_caller and now - empty_since >= 2.0) or (
                            not saw_caller and now - started_at >= 60.0
                        ):
                            logger.info(
                                "Room %s has no active callers; releasing avatar slot", room_name
                            )
                            break

                    cur_gen = self._buffer.generation
                    if cur_gen != queue_gen:
                        ready_av.clear()
                        queue_gen = cur_gen
                        last_speak_rgb = None
                        idle_blend_remaining = 0

                    if ready_av:
                        rgb, synced_pcm = ready_av.popleft()
                        last_speak_rgb = np.frombuffer(rgb, dtype=np.uint8).reshape(
                            (self._renderer.height, self._renderer.width, 3)
                        )
                        idle_blend_remaining = fade_steps
                    else:
                        rgb = self._renderer.next_idle_frame()
                        if idle_blend_remaining > 0 and last_speak_rgb is not None:
                            # Smoothly fade speaking pose into resting idle across 4 frames (no snap cuts).
                            step_idx = fade_steps - idle_blend_remaining + 1
                            alpha = step_idx / (fade_steps + 1)
                            idle_arr = np.frombuffer(rgb, dtype=np.uint8).reshape(
                                (self._renderer.height, self._renderer.width, 3)
                            )
                            blended = (
                                last_speak_rgb.astype(np.float32) * (1.0 - alpha)
                                + idle_arr.astype(np.float32) * alpha
                            )
                            rgb = np.clip(blended, 0.0, 255.0).astype(np.uint8).tobytes()
                            idle_blend_remaining -= 1
                        synced_pcm = b"\x00" * (samples_per_frame * 2)

                    vframe = rtc.VideoFrame(
                        self._renderer.width,
                        self._renderer.height,
                        rtc.VideoBufferType.RGB24,
                        rgb,
                    )
                    video_source.capture_frame(vframe)

                    aframe = rtc.AudioFrame(
                        data=synced_pcm,
                        sample_rate=self._settings.tts_sample_rate,
                        num_channels=1,
                        samples_per_channel=samples_per_frame,
                    )
                    await audio_source.capture_frame(aframe)

                    next_tick += frame_interval
                    now_after = time.monotonic()
                    sleep_for = next_tick - now_after
                    if sleep_for > 0:
                        await asyncio.sleep(sleep_for)
                    elif now_after - next_tick > 0.25:
                        next_tick = now_after
            finally:
                self._running = False
                producer_task.cancel()
        finally:
            self._running = False
            close_fn = getattr(self._renderer, "close", None)
            if callable(close_fn):
                close_fn()
            if sessions is not None:
                current = sessions.get(room_name)
                if current is not None and current.publisher is self:
                    sessions.pop(room_name, None)
            if self._room is not None:
                await self._room.disconnect()

    def stop(self) -> None:
        self._running = False


@dataclass
class AvatarRoomSession:
    """Tracks one active LiveKit room with its own isolated renderer & A/V buffer."""

    room_name: str
    twin_id: str
    renderer: AvatarRenderer
    buffer: SyncedAVBuffer
    publisher: LiveKitAvatarPublisher
    task: asyncio.Task[None] | None = None


class SessionRequest(BaseModel):
    """Payload to start or stop an avatar publisher for a LiveKit room."""

    room_name: str = Field(..., min_length=1)
    twin_id: str = Field(default="default", min_length=1)


_STATE: dict[str, object] = {
    "settings": None,
    "backends": {},
    "render_lock": None,
    "sessions": {},
    "sessions_lock": None,
}


def _ensure_initialized() -> tuple[
    Settings,
    dict[str, object],
    asyncio.Lock,
    dict[str, AvatarRoomSession],
    asyncio.Lock,
]:
    if _STATE["settings"] is None:
        settings = load_settings()
        _STATE["settings"] = settings
        _STATE["render_lock"] = asyncio.Lock()
        _STATE["sessions_lock"] = asyncio.Lock()
    return (
        _STATE["settings"],  # type: ignore[return-value]
        _STATE["backends"],  # type: ignore[return-value]
        _STATE["render_lock"],  # type: ignore[return-value]
        _STATE["sessions"],  # type: ignore[return-value]
        _STATE["sessions_lock"],  # type: ignore[return-value]
    )


def _create_isolated_session_renderer(twin_id: str) -> AvatarRenderer:
    """Build a fresh per-room renderer instance sharing only heavy neural weights."""
    settings, backends, _, _, _ = _ensure_initialized()
    profile = resolve_twin_profile(settings, twin_id)

    shared_flashhead = None
    if settings.avatar_engine == "flashhead":
        if "flashhead_model" not in backends:
            backends["flashhead_model"] = FlashHeadSharedModel(
                repo_dir=Path(os.getenv("FLASHHEAD_REPO_DIR", "./third_party/SoulX-FlashHead")),
                ckpt_dir=Path(os.getenv("FLASHHEAD_CKPT_DIR", "./models/SoulX-FlashHead-1_3B")),
                wav2vec_dir=Path(os.getenv("WAV2VEC_DIR", "./models/wav2vec2-base-960h")),
                model_type=os.getenv("FLASHHEAD_MODEL_TYPE", "lite"),
            )
        shared_flashhead = backends["flashhead_model"]  # type: ignore[assignment]

    return create_avatar_renderer(
        engine=settings.avatar_engine,
        listen_video=profile.listen_video,
        speak_video=profile.speak_video,
        portrait_path=profile.portrait_path,
        width=settings.avatar_width,
        height=settings.avatar_height,
        fps=settings.avatar_fps,
        twin_id=profile.twin_id,
        shared_flashhead_model=shared_flashhead,
    )


def get_or_create_room_buffer(room_name: str, twin_id: str = "default") -> SyncedAVBuffer:
    """Synchronously allocate or return an isolated per-room session buffer (enforces slot cap)."""
    settings, _, render_lock, sessions, _ = _ensure_initialized()
    safe_twin_id = sanitize_twin_id(twin_id)
    if room_name not in sessions:
        if len(sessions) >= settings.avatar_max_sessions:
            raise HTTPException(
                status_code=429,
                detail=f"Max concurrent GPU avatar sessions ({settings.avatar_max_sessions}) reached.",
            )
        renderer = _create_isolated_session_renderer(safe_twin_id)
        buf = SyncedAVBuffer(settings.tts_sample_rate, settings.avatar_fps, on_clear=renderer.reset)
        pub = LiveKitAvatarPublisher(settings, renderer, buf, render_lock)
        sessions[room_name] = AvatarRoomSession(
            room_name=room_name,
            twin_id=safe_twin_id,
            renderer=renderer,
            buffer=buf,
            publisher=pub,
        )
    return sessions[room_name].buffer


async def ensure_room_session(room_name: str, twin_id: str = "default") -> AvatarRoomSession:
    """Safely allocate an isolated room session under sessions_lock without event-loop races."""
    settings, _, render_lock, sessions, sessions_lock = _ensure_initialized()
    safe_twin_id = sanitize_twin_id(twin_id)
    async with sessions_lock:
        if room_name in sessions:
            return sessions[room_name]
        if len(sessions) >= settings.avatar_max_sessions:
            raise HTTPException(
                status_code=429,
                detail=f"Max concurrent GPU avatar sessions ({settings.avatar_max_sessions}) reached.",
            )
        renderer = await asyncio.to_thread(_create_isolated_session_renderer, safe_twin_id)
        if room_name in sessions:
            return sessions[room_name]
        buf = SyncedAVBuffer(settings.tts_sample_rate, settings.avatar_fps, on_clear=renderer.reset)
        pub = LiveKitAvatarPublisher(settings, renderer, buf, render_lock)
        sessions[room_name] = AvatarRoomSession(
            room_name=room_name,
            twin_id=safe_twin_id,
            renderer=renderer,
            buffer=buf,
            publisher=pub,
        )
        return sessions[room_name]


def _prewarm_backend() -> None:
    """Optionally load neural weights and run one Torch compile warmup pass before serving calls."""
    t0 = time.perf_counter()
    renderer = _create_isolated_session_renderer("default")
    settings, _, _, _, _ = _ensure_initialized()
    if settings.avatar_engine in ("flashhead", "musetalk"):
        slice_bytes = b"\x00\x00" * max(1, settings.tts_sample_rate // settings.avatar_fps)
        renderer.step(slice_bytes, settings.tts_sample_rate, speaking=True, flushed=True)
        renderer.reset()
    logger.info("Pre-warmed avatar engine=%s in %.1fs", settings.avatar_engine, time.perf_counter() - t0)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _ensure_initialized()
    if os.getenv("AVATAR_PREWARM", "false").lower() == "true":
        await asyncio.to_thread(_prewarm_backend)
    yield
    sessions: dict[str, AvatarRoomSession] = _STATE["sessions"]  # type: ignore[assignment]
    for sess in list(sessions.values()):
        sess.publisher.stop()
        if sess.task is not None:
            sess.task.cancel()
    sessions.clear()


app = FastAPI(title="Live AI Human Avatar Worker", version="0.3.0", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, object]:
    settings, backends, _, sessions, _ = _ensure_initialized()
    return {
        "status": "ok",
        "engine": settings.avatar_engine,
        "loaded_backends": list(backends.keys()),
        "active_rooms": list(sessions.keys()),
        "max_sessions": settings.avatar_max_sessions,
    }


@app.post("/sessions/start")
async def start_session(req: SessionRequest) -> dict[str, str]:
    """Attach a synced video+audio avatar publisher to a LiveKit room."""
    _, _, _, sessions, _ = _ensure_initialized()
    sess = await ensure_room_session(req.room_name, req.twin_id)
    if sess.task is None or sess.task.done():
        sess.task = asyncio.create_task(sess.publisher.run(req.room_name, sessions=sessions))
        return {"status": "started", "room_name": req.room_name, "twin_id": sess.twin_id}
    return {"status": "already_running", "room_name": req.room_name, "twin_id": sess.twin_id}


@app.post("/sessions/stop")
async def stop_session(req: SessionRequest) -> dict[str, str]:
    """Detach the avatar publisher from a LiveKit room and release its session slot."""
    _, _, _, sessions, _ = _ensure_initialized()
    sess = sessions.pop(req.room_name, None)
    if sess is None:
        return {"status": "not_found", "room_name": req.room_name}
    sess.publisher.stop()
    if sess.task is not None and not sess.publisher._connecting:
        sess.task.cancel()
    return {"status": "stopped", "room_name": req.room_name}


@app.websocket("/ws/{room_name}")
async def avatar_ws_room(websocket: WebSocket, room_name: str) -> None:
    """Attach to an existing room session and receive TTS PCM bytes and flush/clear commands."""
    _, _, _, sessions, _ = _ensure_initialized()
    sess = sessions.get(room_name)
    if sess is None:
        await websocket.close(code=4404, reason="Avatar room session not started")
        return

    buf = sess.buffer
    await websocket.accept()
    try:
        while True:
            msg = await websocket.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if "bytes" in msg and msg["bytes"] is not None:
                await buf.push_pcm(msg["bytes"])
            elif "text" in msg and msg["text"] is not None:
                cmd = json.loads(msg["text"])
                if cmd.get("type") == "clear":
                    await buf.clear()
                elif cmd.get("type") == "flush":
                    await buf.mark_flush()
    except WebSocketDisconnect:
        logger.info("AgentSession audio WebSocket disconnected for room=%s", room_name)


async def _run_server(initial_room: str | None, host: str, port: int) -> None:
    import uvicorn

    _ensure_initialized()
    config = uvicorn.Config(app, host=host, port=port, log_level="info")
    server = uvicorn.Server(config)

    if initial_room:
        await start_session(SessionRequest(room_name=initial_room))

    await server.serve()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Multi-Room Live AI Human Avatar Worker.")
    parser.add_argument(
        "--room",
        default="",
        help="Optional initial LiveKit room to join immediately (otherwise joined dynamically).",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8002)
    args = parser.parse_args()
    asyncio.run(_run_server(args.room or None, args.host, args.port))


if __name__ == "__main__":
    main()
