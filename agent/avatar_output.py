"""Avatar audio sink routing TTS AudioFrames + barge-in clear signals to the GPU Avatar Worker."""

from __future__ import annotations

import asyncio
import json
import logging
import time

import websockets
from livekit import rtc
from livekit.agents.voice import io

logger = logging.getLogger("avatar_output")


class AvatarAudioOutput(io.AudioOutput):
    """Forwards synthesized TTS frames over local WebSocket and reports playback timing to LiveKit."""

    def __init__(
        self,
        *,
        worker_ws_url: str,
        sample_rate: int = 24000,
        prebuffer_delay_sec: float = 0.0,
    ) -> None:
        super().__init__(
            label="twin_avatar_audio",
            capabilities=io.AudioOutputCapabilities(pause=False),
            sample_rate=sample_rate,
        )
        self._worker_ws_url = worker_ws_url
        self._prebuffer_delay_sec = max(0.0, float(prebuffer_delay_sec))
        self._queue: asyncio.Queue[bytes | dict[str, str]] = asyncio.Queue(maxsize=256)
        self._sender_task: asyncio.Task[None] | None = None
        self._flush_task: asyncio.Task[None] | None = None
        self._interrupted_event = asyncio.Event()
        self._pushed_duration: float = 0.0
        self._segment_start: float | None = None
        self._closed = False

    def start(self) -> None:
        """Start background sender task for low-latency non-blocking frame transport."""
        if self._sender_task is None:
            self._sender_task = asyncio.create_task(self._send_loop())

    async def _send_loop(self) -> None:
        """Maintain persistent WebSocket connection to the local Avatar Worker."""
        while not self._closed:
            try:
                async with websockets.connect(self._worker_ws_url, max_size=None) as ws:
                    while not self._closed:
                        item = await self._queue.get()
                        if isinstance(item, bytes):
                            await ws.send(item)
                        else:
                            await ws.send(json.dumps(item))
            except asyncio.CancelledError:
                break
            except (OSError, websockets.exceptions.WebSocketException) as exc:
                logger.debug("Avatar WS reconnect (%s); retrying in 0.5s", exc)
                await asyncio.sleep(0.5)

    async def capture_frame(self, frame: rtc.AudioFrame) -> None:
        """Queue a raw PCM frame and record playout duration for LiveKit interruption tracking."""
        pcm = bytes(frame.data)
        if not pcm:
            return
        await super().capture_frame(frame)
        self.start()

        now = time.monotonic()
        if self._segment_start is None:
            self._segment_start = now
            self._pushed_duration = 0.0
            self.on_playback_started(created_at=now)

        sr = frame.sample_rate or self._sample_rate or 24000
        self._pushed_duration += frame.samples_per_channel / float(sr)

        try:
            self._queue.put_nowait(pcm)
        except asyncio.QueueFull:
            logger.warning("Avatar audio queue full; dropping oldest frame to stay real-time.")
            _ = self._queue.get_nowait()
            self._queue.put_nowait(pcm)

    async def _wait_for_playout(self, total_duration: float, start_time: float | None) -> None:
        """Wait for pushed audio playout unless interrupted, then report playback_finished."""
        elapsed = time.monotonic() - start_time if start_time is not None else 0.0
        remaining = max(0.0, total_duration - elapsed)
        sleep_task = asyncio.create_task(asyncio.sleep(remaining))
        interrupt_task = asyncio.create_task(self._interrupted_event.wait())
        try:
            await asyncio.wait(
                [sleep_task, interrupt_task],
                return_when=asyncio.FIRST_COMPLETED,
            )
            interrupted = self._interrupted_event.is_set()
            if interrupted:
                played = (
                    min(total_duration, max(0.0, time.monotonic() - start_time))
                    if start_time is not None
                    else 0.0
                )
            else:
                played = total_duration
            self._pushed_duration = 0.0
            self._segment_start = None
            self._interrupted_event.clear()
            if self._pending_playback_count > 0:
                self.on_playback_finished(playback_position=played, interrupted=interrupted)
        finally:
            for task in (sleep_task, interrupt_task):
                if not task.done():
                    task.cancel()

    def flush(self) -> None:
        """Signal end of current spoken phrase and schedule playout completion."""
        super().flush()
        self.start()
        try:
            self._queue.put_nowait({"type": "flush"})
        except asyncio.QueueFull:
            pass

        if self._pushed_duration <= 0.0 or self._pending_playback_count <= 0:
            return
        if self._flush_task is not None and not self._flush_task.done():
            self._flush_task.cancel()

        duration = self._pushed_duration + self._prebuffer_delay_sec
        start_time = self._segment_start
        self._interrupted_event.clear()
        self._flush_task = asyncio.create_task(self._wait_for_playout(duration, start_time))

    def clear_buffer(self) -> None:
        """Immediately clear pending audio, notify Avatar Worker, and signal interruption to LiveKit."""
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                break
        try:
            self._queue.put_nowait({"type": "clear"})
        except asyncio.QueueFull:
            pass

        if self._flush_task is not None and not self._flush_task.done():
            self._interrupted_event.set()
            return

        if self._pending_playback_count > 0:
            super().flush()
            played = (
                min(self._pushed_duration, max(0.0, time.monotonic() - self._segment_start))
                if self._segment_start is not None
                else 0.0
            )
            self._pushed_duration = 0.0
            self._segment_start = None
            self._interrupted_event.clear()
            self.on_playback_finished(playback_position=played, interrupted=True)

    async def aclose(self) -> None:
        """Gracefully close sender and pending playout timer."""
        self._closed = True
        for task in (self._flush_task, self._sender_task):
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
