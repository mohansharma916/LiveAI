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


def test_select_calm_idle_frames_filters_mouth_motion() -> None:
    from services.avatar_worker.engines import _select_calm_idle_frames

    w, h = 40, 40
    # 4 talking frames (big delta inside lower-center ROI) followed by 12 calm frames
    talking = []
    for k in range(4):
        arr = np.full((h, w, 3), 20, dtype=np.uint8)
        arr[20:32, 12:28] = 200 if k % 2 == 0 else 20
        talking.append(arr.tobytes())
    calm_base = np.full((h, w, 3), 20, dtype=np.uint8)
    calm = [calm_base.tobytes() for _ in range(12)]

    selected, is_calm = _select_calm_idle_frames(talking + calm, w, h, mouth_diff_threshold=2.0)
    assert is_calm is True
    assert len(selected) == 12
    assert all(frame == calm[0] for frame in selected)

    # All-talking clip freezes on the single calmest frame instead of flapping lips
    frozen, calm_flag = _select_calm_idle_frames(talking, w, h, mouth_diff_threshold=2.0)
    assert calm_flag is False
    assert len(frozen) == 1


def test_face_composite_preserves_crisp_background(tmp_path: Path) -> None:
    from PIL import Image

    from services.avatar_worker.engines import build_face_composite_spec

    base_rgb = np.full((720, 720, 3), 30, dtype=np.uint8)
    # Textured border that must stay verbatim outside crop
    base_rgb[:20, :20] = 210
    portrait = tmp_path / "portrait.png"
    Image.fromarray(base_rgb, mode="RGB").save(portrait)

    def _fake_detector(_img: np.ndarray):
        return ([[0.35, 0.28, 0.65, 0.68]], [0.99])

    spec = build_face_composite_spec(
        portrait_path=portrait,
        base_rgb=base_rgb,
        crop_ratio=2.0,
        face_detector=_fake_detector,
    )
    assert spec is not None
    assert spec.crop_portrait_path.exists()

    gen = np.full((512, 512, 3), 180, dtype=np.uint8)
    out = np.frombuffer(spec.compose(gen), dtype=np.uint8).reshape((720, 720, 3))
    # Untouched crisp top-left background
    assert np.array_equal(out[:20, :20], base_rgb[:20, :20])
    # Animated center inside inner ellipse receives generated pixel values
    cy = (spec.crop_box[1] + spec.crop_box[3]) // 2
    cx = (spec.crop_box[0] + spec.crop_box[2]) // 2
    assert int(out[cy, cx, 0]) == 180


def test_chatterbox_multilingual_releases_lock_before_yielding(tmp_path: Path) -> None:
    import wave

    from services.tts_server.app import _STATE, _generate_chatterbox_multilingual_pcm

    ref = tmp_path / "ref.wav"
    with wave.open(str(ref), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes(b"\x00\x00" * (24000 * 6))

    lock = _STATE["lock"]
    assert isinstance(lock, type(_STATE["lock"]))

    class _FakeTensor:
        def __init__(self, arr: np.ndarray) -> None:
            self._arr = arr

        def squeeze(self, _dim: int) -> _FakeTensor:
            return _FakeTensor(self._arr.squeeze(0))

        def clamp(self, lo: float, hi: float) -> _FakeTensor:
            return _FakeTensor(np.clip(self._arr, lo, hi))

        def cpu(self) -> _FakeTensor:
            return self

        def numpy(self) -> np.ndarray:
            return self._arr

    class _FakeEngine:
        def prepare_conditionals(self, *_a, **_kw) -> None:
            assert lock.locked()

        def generate(self, *_a, repetition_penalty: float = 0.0, **_kw):
            assert lock.locked()
            assert repetition_penalty > 0.0
            return _FakeTensor(np.full((1, 2400), 0.25, dtype=np.float32))

    stream = _generate_chatterbox_multilingual_pcm(_FakeEngine(), "Hello there.", ref, 24000)
    first_chunk = next(stream)
    assert len(first_chunk) > 0
    # Crucial: yielding must NEVER hold the model lock (would deadlock StreamingResponse on slow clients)
    assert not lock.locked()
    list(stream)


def test_flashhead_drain_pending_tail_keeps_motion_warm(tmp_path: Path) -> None:
    class _Model:
        sample_rate = 16000
        tgt_fps = 25
        frame_num = 7
        motion_frames_num = 2
        cached_audio_len = 16000 * 2
        audio_start_idx = 43
        audio_end_idx = 50
        chunk_samples = 3200  # 5 frames @ 25 fps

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
            return np.full((7, 16, 16, 3), fill_value=88, dtype=np.uint8)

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
    slice_pcm = b"\x04\x00" * 960
    assert renderer.consume_step(slice_pcm, 24000, speaking=True, flushed=False) == []
    assert renderer.consume_step(slice_pcm, 24000, speaking=True, flushed=False) == []
    # Inter-sentence TTS gap drains the 2 partial frames WITHOUT resetting motion continuity
    # and WITHOUT corrupting sliding wav2vec audio history with trailing zero-padding.
    tail = renderer.drain_pending_tail()
    assert len(tail) == 2
    assert model.resets == 0
    assert float(renderer._audio_dq[-1]) > 0.0
    assert renderer.consume_step(b"", 24000, speaking=False, flushed=True) == []
    assert model.resets == 1


def test_find_closed_mouth_run_and_human_idle_synthesis(tmp_path: Path) -> None:
    from PIL import Image

    from services.avatar_worker.visual_polish import (
        StudioBackgroundCleaner,
        build_studio_backdrop,
        find_closed_mouth_run,
        synthesize_human_idle_frames,
    )

    gaps = [0.04, 0.055, 0.032] + [0.0006] * 24 + [0.045, 0.0]
    assert find_closed_mouth_run(gaps, max_gap=0.015, min_run=12) == (3, 26)

    backdrop = build_studio_backdrop(128, 128)
    assert backdrop.shape == (128, 128, 3)
    assert float(backdrop[64, 64].mean()) > float(backdrop[0, 0].mean())

    # Synthetic textured 128x128 portrait builds a smooth breathing multi-frame idle sequence
    rng = np.random.default_rng(7)
    arr = rng.integers(30, 210, size=(128, 128, 3), dtype=np.uint8)
    frames = synthesize_human_idle_frames(arr, fps=25, duration_sec=1.6)
    assert len(frames) >= 25
    assert frames[0] == arr.tobytes()
    assert len({frames[0], frames[len(frames) // 2]}) >= 2

    cleaner = StudioBackgroundCleaner(128, 128, enabled=True)
    try:
        tiny = np.full((16, 16, 3), 90, dtype=np.uint8)
        assert cleaner.clean_portrait(tiny) is tiny
    finally:
        cleaner.close()

    # SoulXFlashHeadRenderer.step() must serve next_idle_frame() from living idle frames
    class _Model:
        sample_rate = 16000
        tgt_fps = 25
        frame_num = 7
        motion_frames_num = 2
        cached_audio_len = 16000 * 2
        audio_start_idx = 43
        audio_end_idx = 50
        chunk_samples = 3200

        def __init__(self) -> None:
            self.pipeline: dict[str, object] = {}

        def prepare_portrait(self, _p: Path, **_kw) -> None:
            return None

        def reset_motion(self, _p: Path | None = None) -> None:
            return None

        def get_audio_embedding(self, _pl, arr_in: np.ndarray, _s: int, _e: int):
            return len(arr_in)

        def run_pipeline(self, _pl, _emb):
            return np.full((7, 128, 128, 3), fill_value=95, dtype=np.uint8)

    p = tmp_path / "textured.png"
    Image.fromarray(arr, mode="RGB").save(p)
    renderer = SoulXFlashHeadRenderer(
        shared_model=_Model(),  # type: ignore[arg-type]
        portrait_path=p,
        listen_video=tmp_path / "missing.mp4",
        width=128,
        height=128,
        fps=25,
    )
    try:
        idle_seen = {renderer.step(b"\x00" * 1920, 24000, speaking=False)[0] for _ in range(25)}
        assert len(idle_seen) > 1
    finally:
        renderer.close()


@pytest.mark.asyncio
async def test_local_cloning_tts_reuses_persistent_http_client() -> None:
    from agent.tts_client import LocalCloningTTS

    plugin = LocalCloningTTS(
        base_url="http://127.0.0.1:8011",
        voice_ref_path="twins/default/twin_voice_24k.wav",
        sample_rate=24000,
    )
    c1 = plugin.get_http_client()
    c2 = plugin.get_http_client()
    assert c1 is c2
    assert not c1.is_closed
    await plugin.aclose()
    assert c1.is_closed


def test_hindi_tts_accent_routing_loanwords_and_crossfade_loop(tmp_path: Path) -> None:
    import wave

    from services.avatar_worker.visual_polish import crossfade_loop_frames
    from services.tts_server.app import _STATE, _generate_chatterbox_multilingual_pcm

    # Inline English loanword stays inside Hindi phrase; terminal sentence split stays separate
    assert _split_script_segments("मैं आज meeting के लिए ready हूँ।") == [
        ("hi", "मैं आज meeting के लिए ready हूँ।")
    ]
    assert _split_script_segments("Hello! मैं बिल्कुल ठीक हूँ।") == [
        ("en", "Hello!"),
        ("hi", "मैं बिल्कुल ठीक हूँ।"),
    ]

    en_ref = tmp_path / "twin_voice_24k.wav"
    hi_ref = tmp_path / "twin_voice_hi_24k.wav"
    for p, val in ((en_ref, 1), (hi_ref, 2)):
        with wave.open(str(p), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes((val.to_bytes(2, "little")) * (24000 * 6))

    calls: list[dict[str, object]] = []

    class _FakeTensor:
        def __init__(self, arr: np.ndarray) -> None:
            self._arr = arr

        def squeeze(self, _dim: int) -> _FakeTensor:
            return _FakeTensor(self._arr.squeeze(0))

        def clamp(self, lo: float, hi: float) -> _FakeTensor:
            return _FakeTensor(np.clip(self._arr, lo, hi))

        def cpu(self) -> _FakeTensor:
            return self

        def numpy(self) -> np.ndarray:
            return self._arr

    class _FakeMtlEngine:
        def __init__(self) -> None:
            self.conds = None
            self.prepared: list[str] = []

        def prepare_conditionals(self, path: str, **_kw) -> None:
            self.prepared.append(path)
            self.conds = {"ref": path}

        def generate(self, text: str, *, language_id: str, cfg_weight: float, repetition_penalty: float, **_kw):
            calls.append(
                {
                    "text": text,
                    "lang": language_id,
                    "cfg": cfg_weight,
                    "rep": repetition_penalty,
                    "cond": dict(self.conds or {}),
                }
            )
            return _FakeTensor(np.full((1, 2400), 0.1, dtype=np.float32))

    engine = _FakeMtlEngine()
    _STATE["cond_cache"] = {}
    _STATE["cond_key"] = None

    # 1. With native twin_voice_hi_24k.wav present: uses Hindi ref + native CFG (0.25) and rep=2.0
    list(_generate_chatterbox_multilingual_pcm(engine, "नमस्ते! आप कैसे हैं?", en_ref, 24000))
    assert calls[-1]["lang"] == "hi"
    assert calls[-1]["cfg"] == 0.25
    assert calls[-1]["rep"] == 2.0
    assert str(hi_ref.resolve()) in str(calls[-1]["cond"])

    # 2. Without native Hindi WAV: uses cfg=0.0 on Hindi to avoid English accent bleed
    hi_ref.unlink()
    _STATE["cond_cache"] = {}
    _STATE["cond_key"] = None
    list(_generate_chatterbox_multilingual_pcm(engine, "मैं ठीक हूँ।", en_ref, 24000))
    assert calls[-1]["cfg"] == 0.0
    assert calls[-1]["text"] == "मैं ठीक हूँ."

    # Crossfade forward loop preserves frame count minus blend overlap smoothly
    raw = [np.full((8, 8, 3), i * 10, dtype=np.uint8).tobytes() for i in range(16)]
    looped = crossfade_loop_frames(raw, 8, 8, blend_len=4)
    assert len(looped) == 12
    assert looped[0] == raw[4]


def test_wav_loop_taper_and_cosyvoice_prompt_text_wiring(tmp_path: Path) -> None:
    import json
    import wave

    from agent.config import Settings
    from agent.twin_registry import resolve_twin_profile
    from services.tts_server.app import _STATE

    # 1. Short reference WAV is smoothed with edge tapers + silence gap (no hard jump seam)
    short_wav = tmp_path / "short_ref.wav"
    n_samples = 24000 * 2  # 2.0s (< 5.5s threshold)
    pcm_in = np.full(n_samples, 12000, dtype="<i2")
    with wave.open(str(short_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes(pcm_in.tobytes())

    extended, cleanup = _ensure_min_duration_wav(short_wav, min_seconds=5.5)
    assert cleanup is not None and extended.exists()
    try:
        with wave.open(str(extended), "rb") as wf_out:
            out_rate = wf_out.getframerate()
            out_frames = wf_out.getnframes()
            out_pcm = np.frombuffer(wf_out.readframes(out_frames), dtype="<i2")
        assert out_frames / out_rate >= 5.5
        # Boundary after first copy must taper down to 0 + 40ms silent gap
        assert int(out_pcm[n_samples - 1]) == 0
        assert np.all(out_pcm[n_samples : n_samples + int(out_rate * 0.04)] == 0)
    finally:
        cleanup.unlink(missing_ok=True)

    # 2. TwinProfile reads consent_transcript and CosyVoice mode receives req.prompt_text
    twin_dir = tmp_path / "mohan"
    twin_dir.mkdir()
    (twin_dir / "twin_manifest.json").write_text(
        json.dumps(
            {
                "subject_name": "Mohan",
                "consent_transcript": "I am Mohan and I authorize cloning my voice.",
                "files": {"voice_wav": str(short_wav)},
            }
        ),
        encoding="utf-8",
    )
    settings = Settings(twins_dir=tmp_path)
    profile = resolve_twin_profile(settings, "mohan")
    assert profile.voice_prompt_text == "I am Mohan and I authorize cloning my voice."

    captured: list[tuple[str, str]] = []

    class _FakeCosy:
        def inference_zero_shot(self, text: str, prompt_text: str, _ref: str, stream: bool = True):
            captured.append((text, prompt_text))
            yield {"tts_speech": type("T", (), {
                "squeeze": lambda s, _d: s,
                "clamp": lambda s, _a, _b: s,
                "cpu": lambda s: s,
                "numpy": lambda s: np.zeros(480, dtype=np.float32),
            })()}

    prev_mode, prev_engine = _STATE["mode"], _STATE["engine"]
    _STATE["mode"] = "cosyvoice"
    _STATE["engine"] = _FakeCosy()
    try:
        client = TestClient(app)
        resp = client.post(
            "/v1/tts/stream",
            json={
                "text": "नमस्ते!",
                "voice_ref_path": str(short_wav),
                "sample_rate": 24000,
                "prompt_text": profile.voice_prompt_text,
            },
        )
        assert resp.status_code == 200
        assert captured == [("नमस्ते!", "I am Mohan and I authorize cloning my voice.")]
    finally:
        _STATE["mode"] = prev_mode
        _STATE["engine"] = prev_engine

    # 3. LocalCloningTTS forwards prompt_text in payload
    plugin = LocalCloningTTS(
        base_url="http://127.0.0.1:9",
        voice_ref_path=str(short_wav),
        sample_rate=24000,
        prompt_text=profile.voice_prompt_text,
    )
    assert plugin._prompt_text == profile.voice_prompt_text
