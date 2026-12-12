"""Unit tests for TTS streaming adapter, AudioOutput barge-in tracking, and GPU buffer isolation."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import numpy as np
import pytest
import uvicorn
from fastapi.testclient import TestClient
from livekit import rtc
from livekit.agents import tokenize, tts

from agent.avatar_output import AvatarAudioOutput
from agent.tts_client import LocalCloningTTS
from services.avatar_worker.engines import LoopPreviewRenderer, SoulXFlashHeadRenderer
from services.avatar_worker.worker import SyncedAVBuffer
from services.tts_server.app import (
    _ensure_min_duration_wav,
    _split_script_segments,
    app,
)


@pytest.mark.asyncio
async def test_synced_av_buffer_clear_drops_queued_speech() -> None:
    buf = SyncedAVBuffer(sample_rate=24000, fps=25)
    assert buf.bytes_per_video_frame == 1920  # (24000 / 25) * 2 bytes

    await buf.push_pcm(b"\x01\x02" * 2000)
    slice_one, speaking = await buf.pop_video_slice()
    assert speaking is True
    assert len(slice_one) == 1920

    await buf.clear()
    slice_after_clear, speaking_after = await buf.pop_video_slice()
    assert speaking_after is False
    assert slice_after_clear == b"\x00" * 1920


def test_loop_preview_renderer_synthetic_fallback(tmp_path: Path) -> None:
    renderer = LoopPreviewRenderer(
        listen_video=tmp_path / "missing_listen.mp4",
        speak_video=tmp_path / "missing_speak.mp4",
        width=160,
        height=120,
        fps=25,
    )
    idle = renderer.next_idle_frame()
    speech = renderer.render_speech_frame(b"\x10\x20" * 960, sample_rate=24000)
    assert len(idle) == 160 * 120 * 3
    assert len(speech) == 160 * 120 * 3


def test_tts_server_mock_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TTS_MOCK", "true")
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["mode"] == "mock"

        resp = client.post(
            "/v1/tts/stream",
            json={"text": "Hello from Live AI Human.", "sample_rate": 24000},
        )
        assert resp.status_code == 200
        assert len(resp.content) > 0
        assert len(resp.content) % 2 == 0


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS say test runs on macOS only")
def test_tts_server_macos_say_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TTS_MOCK", "false")
    monkeypatch.setenv("TTS_ENGINE", "macos_say")
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["mode"] == "macos_say"

        resp = client.post(
            "/v1/tts/stream",
            json={"text": "Hello Mohan, welcome to your call.", "sample_rate": 24000},
        )
        assert resp.status_code == 200
        assert len(resp.content) > 1000
        assert len(resp.content) % 2 == 0


@pytest.mark.asyncio
async def test_local_cloning_tts_streams_cleanly_via_livekit_adapter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TTS_MOCK", "true")
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=18011, log_level="error"))
    srv_task = asyncio.create_task(srv.serve())
    while not srv.started:
        await asyncio.sleep(0.02)

    try:
        plugin = LocalCloningTTS(
            base_url="http://127.0.0.1:18011",
            voice_ref_path="twins/default/twin_voice_24k.wav",
            sample_rate=24000,
        )
        assert plugin.capabilities.streaming is False

        adapter = tts.StreamAdapter(
            tts=plugin,
            sentence_tokenizer=tokenize.blingfire.SentenceTokenizer(retain_format=True),
        )
        frames: list[rtc.AudioFrame] = []
        async with adapter.stream() as stream:
            stream.push_text("Hello there! ")
            stream.push_text("How can I help today?")
            stream.end_input()
            async for ev in stream:
                frames.append(ev.frame)

        assert len(frames) > 0
        assert all(f.sample_rate == 24000 for f in frames)
    finally:
        srv.should_exit = True
        await srv_task


@pytest.mark.asyncio
async def test_avatar_audio_output_tracks_playback_and_interruption() -> None:
    output = AvatarAudioOutput(worker_ws_url="ws://127.0.0.1:18999/ws/never", sample_rate=24000)
    try:
        frame = rtc.AudioFrame(
            data=b"\x05\x00" * 960,  # 40 ms
            sample_rate=24000,
            num_channels=1,
            samples_per_channel=960,
        )
        await output.capture_frame(frame)
        assert output.captured_playout_segments == 1
        assert output._pending_playback_count == 1

        output.flush()
        ev = await asyncio.wait_for(output.wait_for_playout(), timeout=1.0)
        assert ev.interrupted is False
        assert output._pending_playback_count == 0

        # Mid-stream barge-in via clear_buffer must report interrupted=True
        await output.capture_frame(frame)
        await output.capture_frame(frame)
        output.clear_buffer()
        ev2 = await asyncio.wait_for(output.wait_for_playout(), timeout=0.5)
        assert ev2.interrupted is True
        assert output._pending_playback_count == 0
    finally:
        await output.aclose()


def test_neural_session_av_alignment_and_isolated_sessions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FLASHHEAD_CHUNK_SAMPLES", "3200")  # 0.2s @ 16k = 5 frames @ 25fps

    class _FakeFlashHeadModel:
        def __init__(self) -> None:
            self.pipeline: dict[str, object] = {"marker": 0}
            self.cached_audio_len = 12800
            self.audio_start_idx = 167
            self.audio_end_idx = 200
            self.motion_frames_num = 2
            self.chunk_samples = 3200
            self._active_portrait: Path | None = None
            self.reset_calls = 0

        def prepare_portrait(
            self, portrait_path: Path, *, base_seed: int = 42, use_face_crop: bool | None = None
        ) -> None:
            resolved = portrait_path.resolve()
            self.pipeline["marker"] = 111 if "twin_a" in str(resolved) else 222
            self._active_portrait = resolved

        def reset_motion(self, _portrait_path: Path | None = None) -> None:
            self.reset_calls += 1

        def get_audio_embedding(self, _pipeline, audio_array: np.ndarray, _start: int, _end: int):
            return len(audio_array)

        def run_pipeline(self, pipeline, _audio_embeds):
            total = self.motion_frames_num + 5
            marker = int(pipeline["marker"])  # type: ignore[arg-type]
            return np.full((total, 16, 16, 3), fill_value=marker, dtype=np.uint8)

    p_a = tmp_path / "twin_a.png"
    p_b = tmp_path / "twin_b.png"
    p_a.write_bytes(b"png")
    p_b.write_bytes(b"png")

    shared = _FakeFlashHeadModel()
    sess_a = SoulXFlashHeadRenderer(
        shared_model=shared,  # type: ignore[arg-type]
        portrait_path=p_a,
        listen_video=tmp_path / "none_a.mp4",
        width=16,
        height=16,
        fps=25,
    )
    sess_b = SoulXFlashHeadRenderer(
        shared_model=shared,  # type: ignore[arg-type]
        portrait_path=p_b,
        listen_video=tmp_path / "none_b.mp4",
        width=16,
        height=16,
        fps=25,
    )

    slice_pcm = b"\x2a\x00" * 960  # 40 ms @ 24 kHz
    # Warmup first 4 slices hold silence while waiting for the 5th slice to complete the 0.2s block
    for i in range(4):
        _, out_pcm = sess_a.step(slice_pcm, 24000, speaking=True, flushed=False)
        assert out_pcm == b"\x00" * len(slice_pcm), f"expected synced silence at warmup {i}"

    # 5th slice triggers neural block -> emits first synced twin-A frame (pixel 111) + non-silent PCM
    rgb_a, out_a = sess_a.step(slice_pcm, 24000, speaking=True, flushed=False)
    assert out_a == slice_pcm
    assert rgb_a[0] == 111

    # Flush a short 1-slice tail on twin B (pixel 222) -> padded tail renders immediately without affecting twin A
    rgb_b, out_b = sess_b.step(slice_pcm, 24000, speaking=True, flushed=True)
    assert out_b == slice_pcm
    assert rgb_b[0] == 222

    # Resetting B on barge-in does not wipe A's pending synchronized slices
    sess_b.reset()
    assert len(sess_a._pending_pcm_slices) == 4


def test_ensure_min_duration_wav_extends_short_clip(tmp_path: Path) -> None:
    import wave

    short_wav = tmp_path / "short.wav"
    long_wav = tmp_path / "long.wav"
    sr = 24000
    for path, secs in ((short_wav, 2.0), (long_wav, 6.0)):
        with wave.open(str(path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(b"\x01\x00" * int(sr * secs))

    unchanged, tmp_none = _ensure_min_duration_wav(long_wav, min_seconds=5.5)
    assert unchanged == long_wav
    assert tmp_none is None

    extended, tmp_created = _ensure_min_duration_wav(short_wav, min_seconds=5.5)
    try:
        assert tmp_created is not None and extended == tmp_created
        with wave.open(str(extended), "rb") as wf:
            assert (wf.getnframes() / wf.getframerate()) >= 5.5
    finally:
        if tmp_created is not None:
            tmp_created.unlink(missing_ok=True)


def test_split_script_segments_handles_hindi_english_and_tags() -> None:
    assert _split_script_segments("Hello Kapil! [chuckle] How are you?") == [
        ("en", "Hello Kapil! How are you?")
    ]
    assert _split_script_segments("नमस्ते कपिल, आप कैसे हैं?") == [
        ("hi", "नमस्ते कपिल, आप कैसे हैं?")
    ]
    assert _split_script_segments("Hello! मैं बिल्कुल ठीक हूँ।") == [
        ("en", "Hello!"),
        ("hi", "मैं बिल्कुल ठीक हूँ।"),
    ]


def test_flashhead_consume_step_batches_and_resets_motion(tmp_path: Path) -> None:
    class _Model:
        sample_rate = 16000
        tgt_fps = 25
        frame_num = 7
        motion_frames_num = 2
        cached_audio_len = 16000 * 2
        audio_start_idx = 43
        audio_end_idx = 50
        chunk_samples = 3200  # 0.2s = 5 frames @ 25 fps

        def __init__(self) -> None:
            self.pipeline: dict[str, object] = {}
            self.resets = 0

        def prepare_portrait(self, _p: Path, **_kw) -> None:
            return None

        def reset_motion(self, _p: Path | None = None) -> None:
            self.resets += 1

        def get_audio_embedding(self, _pl, arr: np.ndarray, _s: int, _e: int):
            return len(arr)

        def run_pipeline(self, _pl, _emb):
            return np.full((7, 16, 16, 3), fill_value=77, dtype=np.uint8)

    p = tmp_path / "twin.png"
    p.write_bytes(b"png")
    model = _Model()
    renderer = SoulXFlashHeadRenderer(
        shared_model=model,  # type: ignore[arg-type]
        portrait_path=p,
        listen_video=tmp_path / "none.mp4",
        width=16,
        height=16,
        fps=25,
    )
    slice_pcm = b"\x05\x00" * 960
    for _ in range(4):
        assert renderer.consume_step(slice_pcm, 24000, speaking=True, flushed=False) == []
    batch = renderer.consume_step(slice_pcm, 24000, speaking=True, flushed=True)
    assert len(batch) == 5
    assert all(pcm == slice_pcm and rgb[0] == 77 for rgb, pcm in batch)
    assert model.resets >= 1
