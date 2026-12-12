"""Pluggable Digital Twin avatar rendering engines with per-session state & A/V alignment."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from collections import deque
from pathlib import Path
from typing import Protocol

import numpy as np

logger = logging.getLogger("avatar_engines")


class AvatarRenderer(Protocol):
    """Interface for converting speech PCM chunks or idle state into RGB24 video frames."""

    width: int
    height: int
    fps: int

    def next_idle_frame(self) -> bytes:
        """Return next RGB24 frame bytes while listening/idle."""

    def render_speech_frame(self, pcm_s16le: bytes, sample_rate: int) -> bytes:
        """Return next RGB24 frame bytes for a single PCM slice (legacy/direct helper)."""

    def step(
        self,
        pcm_s16le: bytes,
        sample_rate: int,
        *,
        speaking: bool,
        flushed: bool = False,
    ) -> tuple[bytes, bytes]:
        """Advance one video frame tick and return (rgb_frame, time_aligned_pcm_slice)."""

    def reset(self) -> None:
        """Clear any buffered synthesis frames immediately on user barge-in."""


def _decode_mp4_to_rgb_frames(
    video_path: Path,
    width: int,
    height: int,
    *,
    max_seconds: float = 10.0,
) -> list[bytes]:
    """Decode up to max_seconds of an MP4 loop into raw RGB24 frames (caps RAM usage)."""
    if not video_path.exists():
        return []
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(video_path),
        "-t",
        f"{max_seconds:.2f}",
        "-vf",
        f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0 or not proc.stdout:
        logger.warning("Failed decoding %s: %s", video_path, proc.stderr.decode(errors="ignore"))
        return []
    frame_bytes = width * height * 3
    total = len(proc.stdout) // frame_bytes
    return [proc.stdout[i * frame_bytes : (i + 1) * frame_bytes] for i in range(total)]


def _build_pingpong_cycle(frames: list[bytes]) -> list[bytes]:
    """Mirror frames [0..N-1, N-2..1] so short listening loops never snap at seam boundaries."""
    if len(frames) <= 2:
        return frames
    return frames + frames[-2:0:-1]


def resample_pcm_s16le_to_float16k(pcm_s16le: bytes, src_rate: int) -> np.ndarray:
    """Convert mono s16le PCM bytes at src_rate into float32 [-1.0, 1.0] mono 16 kHz samples."""
    audio = np.frombuffer(pcm_s16le, dtype=np.int16).astype(np.float32) / 32768.0
    if len(audio) == 0 or src_rate == 16000:
        return audio
    out_len = max(1, round(len(audio) * 16000 / src_rate))
    src_x = np.linspace(0.0, 1.0, num=len(audio), endpoint=False)
    dst_x = np.linspace(0.0, 1.0, num=out_len, endpoint=False)
    return np.interp(dst_x, src_x, audio).astype(np.float32)


def _resize_rgb_array(frame: np.ndarray, width: int, height: int) -> bytes:
    """Resize/crop uint8 HxWx3 RGB array to (height, width, 3) bytes."""
    if frame.shape[0] == height and frame.shape[1] == width:
        return np.ascontiguousarray(frame, dtype=np.uint8).tobytes()
    try:
        import cv2  # type: ignore

        resized = cv2.resize(frame, (width, height), interpolation=cv2.INTER_LANCZOS4)
        return np.ascontiguousarray(resized, dtype=np.uint8).tobytes()
    except ImportError:
        from PIL import Image

        resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.BICUBIC)
        img = Image.fromarray(frame.astype(np.uint8), mode="RGB").resize((width, height), resample)
        return img.tobytes()


class LoopPreviewRenderer:
    """CPU/macOS-safe renderer using bounded listening/speaking loops + audio energy overlay."""

    def __init__(
        self,
        listen_video: Path,
        speak_video: Path,
        width: int = 720,
        height: int = 720,
        fps: int = 25,
        max_loop_seconds: float = 10.0,
    ) -> None:
        self.width = width
        self.height = height
        self.fps = fps
        self._listen_frames = _build_pingpong_cycle(
            _decode_mp4_to_rgb_frames(listen_video, width, height, max_seconds=max_loop_seconds)
        )
        self._speak_frames = _build_pingpong_cycle(
            _decode_mp4_to_rgb_frames(speak_video, width, height, max_seconds=max_loop_seconds)
        )
        if not self._listen_frames:
            self._listen_frames = [self._synthetic_frame(speaking=False, energy=0.0)]
        if not self._speak_frames:
            self._speak_frames = self._listen_frames
        self._listen_idx = 0
        self._speak_idx = 0

    def _synthetic_frame(self, speaking: bool, energy: float) -> bytes:
        arr = np.full((self.height, self.width, 3), 24, dtype=np.uint8)
        cx, cy = self.width // 2, self.height // 2
        radius = min(self.width, self.height) // 4
        y, x = np.ogrid[: self.height, : self.width]
        circle = (x - cx) ** 2 + (y - cy) ** 2 <= radius**2
        arr[circle] = [56, 130, 246] if not speaking else [34, 197, 94]
        if speaking:
            bar_h = max(6, min(48, int(energy * 160)))
            arr[cy + radius // 2 - bar_h : cy + radius // 2 + bar_h, cx - 50 : cx + 50] = [
                255,
                255,
                255,
            ]
        return arr.tobytes()

    def next_idle_frame(self) -> bytes:
        frame = self._listen_frames[self._listen_idx % len(self._listen_frames)]
        self._listen_idx += 1
        return frame

    def render_speech_frame(self, pcm_s16le: bytes, sample_rate: int) -> bytes:
        if len(self._speak_frames) > 1:
            frame = self._speak_frames[self._speak_idx % len(self._speak_frames)]
            self._speak_idx += 1
            return frame
        samples = np.frombuffer(pcm_s16le, dtype=np.int16).astype(np.float32) / 32768.0
        energy = float(np.sqrt(np.mean(samples**2))) if len(samples) else 0.0
        return self._synthetic_frame(speaking=True, energy=energy)

    def step(
        self,
        pcm_s16le: bytes,
        sample_rate: int,
        *,
        speaking: bool,
        flushed: bool = False,
    ) -> tuple[bytes, bytes]:
        if speaking:
            return self.render_speech_frame(pcm_s16le, sample_rate), pcm_s16le
        return self.next_idle_frame(), pcm_s16le

    def reset(self) -> None:
        self._speak_idx = 0


class _BufferedNeuralMixin:
    """Shared per-session chunk accumulation, flush tail padding, and A/V frame pairing."""

    width: int
    height: int
    fps: int
    _block_samples: int
    _idle_fallback: LoopPreviewRenderer
    _audio_16k_buf: np.ndarray
    _frame_queue: deque[bytes]
    _pending_pcm_slices: deque[bytes]

    def _init_session_queues(self, block_samples: int) -> None:
        self._block_samples = block_samples
        self._audio_16k_buf = np.zeros(0, dtype=np.float32)
        self._frame_queue = deque()
        self._pending_pcm_slices = deque()

    def _synthesize_block_frames(self, audio_block: np.ndarray) -> list[bytes]:
        raise NotImplementedError

    def _on_utterance_flushed(self) -> None:
        """Reset continuity buffers after synthesizing the final flushed tail of an utterance."""

    def _drain_pending_blocks(self, *, flush: bool = False) -> None:
        while len(self._audio_16k_buf) >= self._block_samples:
            block = self._audio_16k_buf[: self._block_samples]
            self._audio_16k_buf = self._audio_16k_buf[self._block_samples :]
            self._frame_queue.extend(self._synthesize_block_frames(block))

        if flush and len(self._audio_16k_buf) > 0:
            missing_slices = max(1, len(self._pending_pcm_slices) - len(self._frame_queue))
            padded = np.zeros(self._block_samples, dtype=np.float32)
            tail_len = min(len(self._audio_16k_buf), self._block_samples)
            padded[:tail_len] = self._audio_16k_buf[:tail_len]
            self._audio_16k_buf = np.zeros(0, dtype=np.float32)
            tail_frames = self._synthesize_block_frames(padded)
            self._frame_queue.extend(tail_frames[:missing_slices])
            self._on_utterance_flushed()
        elif flush:
            self._on_utterance_flushed()

    def has_pending_output(self) -> bool:
        return bool(self._frame_queue and self._pending_pcm_slices)

    def pop_ready_pair(self) -> tuple[bytes, bytes] | None:
        """Drain one pre-rendered (rgb_frame, synced_pcm_slice) pair when available."""
        if self._frame_queue and self._pending_pcm_slices:
            return self._frame_queue.popleft(), self._pending_pcm_slices.popleft()
        return None

    def consume_step(
        self,
        pcm_s16le: bytes,
        sample_rate: int,
        *,
        speaking: bool,
        flushed: bool = False,
    ) -> list[tuple[bytes, bytes]]:
        """Accumulate speech PCM and return all newly synthesized (rgb, aligned_pcm) pairs."""
        if speaking:
            self._pending_pcm_slices.append(pcm_s16le)
            audio_16k = resample_pcm_s16le_to_float16k(pcm_s16le, sample_rate)
            if len(audio_16k):
                self._audio_16k_buf = np.concatenate([self._audio_16k_buf, audio_16k])
        self._drain_pending_blocks(flush=flushed)
        pairs: list[tuple[bytes, bytes]] = []
        while self._frame_queue and self._pending_pcm_slices:
            pairs.append((self._frame_queue.popleft(), self._pending_pcm_slices.popleft()))
        return pairs

    def render_speech_frame(self, pcm_s16le: bytes, sample_rate: int) -> bytes:
        audio_16k = resample_pcm_s16le_to_float16k(pcm_s16le, sample_rate)
        if len(audio_16k):
            self._audio_16k_buf = np.concatenate([self._audio_16k_buf, audio_16k])
        self._drain_pending_blocks(flush=False)
        if self._frame_queue:
            return self._frame_queue.popleft()
        return self._idle_fallback.next_idle_frame()

    def step(
        self,
        pcm_s16le: bytes,
        sample_rate: int,
        *,
        speaking: bool,
        flushed: bool = False,
    ) -> tuple[bytes, bytes]:
        """Hold each speaking PCM slice until its neural lip-sync frame exists, then emit both."""
        if speaking:
            self._pending_pcm_slices.append(pcm_s16le)
            audio_16k = resample_pcm_s16le_to_float16k(pcm_s16le, sample_rate)
            if len(audio_16k):
                self._audio_16k_buf = np.concatenate([self._audio_16k_buf, audio_16k])
        self._drain_pending_blocks(flush=flushed)

        if self._frame_queue and self._pending_pcm_slices:
            return self._frame_queue.popleft(), self._pending_pcm_slices.popleft()
        return self._idle_fallback.next_idle_frame(), b"\x00" * len(pcm_s16le)

    def reset(self) -> None:
        self._audio_16k_buf = np.zeros(0, dtype=np.float32)
        self._frame_queue.clear()
        self._pending_pcm_slices.clear()


class FlashHeadSharedModel:
    """Heavy shared SoulX-FlashHead weights loaded once across all rooms/twins."""

    def __init__(self, *, repo_dir: Path, ckpt_dir: Path, wav2vec_dir: Path, model_type: str = "lite") -> None:
        if not repo_dir.exists():
            raise FileNotFoundError(
                f"SoulX-FlashHead repo not found at {repo_dir}. Run scripts/setup_gpu_models.sh flashhead first."
            )
        repo_abs = repo_dir.resolve()
        ckpt_abs = ckpt_dir.resolve()
        wav2vec_abs = wav2vec_dir.resolve()
        if str(repo_abs) not in sys.path:
            sys.path.insert(0, str(repo_abs))

        prev_cwd = os.getcwd()
        os.chdir(repo_abs)
        try:
            from flash_head.inference import (  # type: ignore
                get_audio_embedding,
                get_base_data,
                get_infer_params,
                get_pipeline,
                run_pipeline,
            )

            self.get_audio_embedding = get_audio_embedding
            self.get_base_data = get_base_data
            self.run_pipeline = run_pipeline
            self.pipeline = get_pipeline(
                world_size=1,
                ckpt_dir=str(ckpt_abs),
                model_type=model_type,
                wav2vec_dir=str(wav2vec_abs),
            )
            self.infer_params = get_infer_params()
        finally:
            os.chdir(prev_cwd)

        self.sample_rate = int(self.infer_params.get("sample_rate", 16000))
        self.tgt_fps = int(self.infer_params.get("tgt_fps", 25))
        self.frame_num = int(self.infer_params.get("frame_num", 33))
        self.motion_frames_num = int(self.infer_params.get("motion_frames_num", 5))
        cached_duration = int(self.infer_params.get("cached_audio_duration", 8))
        self.cached_audio_len = self.sample_rate * cached_duration
        self.audio_end_idx = cached_duration * self.tgt_fps
        self.audio_start_idx = max(0, self.audio_end_idx - self.frame_num)
        slice_len = max(1, self.frame_num - self.motion_frames_num)
        self.chunk_samples = slice_len * self.sample_rate // self.tgt_fps
        self._active_portrait: Path | None = None

    def prepare_portrait(
        self,
        portrait_path: Path,
        *,
        base_seed: int = 42,
        use_face_crop: bool | None = None,
    ) -> None:
        """Prepare pipeline portrait conditioning when switching between active twins."""
        resolved = portrait_path.resolve()
        if self._active_portrait == resolved:
            return
        if use_face_crop is None:
            use_face_crop = os.getenv("FLASHHEAD_USE_FACE_CROP", "false").lower() == "true"
        self.get_base_data(
            self.pipeline,
            cond_image_path_or_dir=str(resolved),
            base_seed=base_seed,
            use_face_crop=use_face_crop,
        )
        self._active_portrait = resolved

    def reset_motion(self, portrait_path: Path | None = None) -> None:
        """Restore FlashHead latent motion frames back to the resting portrait."""
        if portrait_path is not None:
            self.prepare_portrait(portrait_path)
        reset_fn = getattr(self.pipeline, "reset_person_name", None)
        if callable(reset_fn):
            reset_fn()


class SoulXFlashHeadRenderer(_BufferedNeuralMixin):
    """Per-session SoulX-FlashHead renderer owning isolated portrait path, sliding audio cache, and queues."""

    def __init__(
        self,
        *,
        shared_model: FlashHeadSharedModel,
        portrait_path: Path,
        listen_video: Path,
        width: int = 720,
        height: int = 720,
        fps: int = 25,
    ) -> None:
        self.width = width
        self.height = height
        self.fps = fps
        if not portrait_path.exists():
            raise FileNotFoundError(f"Twin portrait PNG not found: {portrait_path}")

        self._model = shared_model
        self._portrait_path = portrait_path.resolve()
        self._model.prepare_portrait(self._portrait_path)
        self._idle_fallback = LoopPreviewRenderer(
            listen_video=listen_video,
            speak_video=listen_video,
            width=width,
            height=height,
            fps=fps,
        )
        self._audio_dq: deque[float] = deque(
            [0.0] * self._model.cached_audio_len, maxlen=self._model.cached_audio_len
        )
        default_chunk = int(os.getenv("FLASHHEAD_CHUNK_SAMPLES", str(self._model.chunk_samples)))
        self._init_session_queues(default_chunk)

    def next_idle_frame(self) -> bytes:
        return self._idle_fallback.next_idle_frame()

    def _synthesize_block_frames(self, audio_block: np.ndarray) -> list[bytes]:
        self._model.prepare_portrait(self._portrait_path)
        self._audio_dq.extend(audio_block.tolist())
        audio_window = np.asarray(self._audio_dq, dtype=np.float32)
        embeds = self._model.get_audio_embedding(
            self._model.pipeline,
            audio_window,
            self._model.audio_start_idx,
            self._model.audio_end_idx,
        )
        frames = self._model.run_pipeline(self._model.pipeline, embeds)
        frames = frames[self._model.motion_frames_num :]
        arr = frames.detach().cpu().numpy() if hasattr(frames, "detach") else np.asarray(frames)
        if arr.dtype != np.uint8:
            arr = np.clip(arr, 0, 255).astype(np.uint8)
        return [_resize_rgb_array(frame, self.width, self.height) for frame in arr]

    def _on_utterance_flushed(self) -> None:
        self._audio_dq = deque(
            [0.0] * self._model.cached_audio_len, maxlen=self._model.cached_audio_len
        )
        self._model.reset_motion(self._portrait_path)

    def reset(self) -> None:
        super().reset()
        self._on_utterance_flushed()


class MuseTalk15Renderer(_BufferedNeuralMixin):
    """Per-twin/per-session MuseTalk 1.5 renderer owning isolated face material and queues."""

    def __init__(
        self,
        *,
        repo_dir: Path,
        listen_video: Path,
        speak_video: Path,
        avatar_id: str = "default",
        width: int = 720,
        height: int = 720,
        fps: int = 25,
    ) -> None:
        self.width = width
        self.height = height
        self.fps = fps
        if not repo_dir.exists():
            raise FileNotFoundError(
                f"MuseTalk repo not found at {repo_dir}. Run scripts/setup_gpu_models.sh musetalk first."
            )
        if str(repo_dir) not in sys.path:
            sys.path.insert(0, str(repo_dir))

        from scripts.realtime_inference import Avatar  # type: ignore

        self._avatar = Avatar(
            avatar_id=avatar_id,
            video_path=str(speak_video),
            bbox_shift=0,
            batch_size=4,
            preparation=False,
        )
        self._idle_fallback = LoopPreviewRenderer(
            listen_video=listen_video,
            speak_video=speak_video,
            width=width,
            height=height,
            fps=fps,
        )
        self._init_session_queues(int(16000 * 0.16))  # 4 frames @ 25 fps

    def next_idle_frame(self) -> bytes:
        return self._idle_fallback.next_idle_frame()

    def _synthesize_block_frames(self, audio_block: np.ndarray) -> list[bytes]:
        if hasattr(self._avatar, "inference_chunk"):
            return [
                _resize_rgb_array(bgr[:, :, ::-1], self.width, self.height)
                for bgr in self._avatar.inference_chunk(audio_block, fps=self.fps)
            ]
        # Fallback if a specific MuseTalk fork lacks inference_chunk
        count = max(1, round((len(audio_block) / 16000.0) * self.fps))
        return [self._idle_fallback.next_idle_frame() for _ in range(count)]


def create_avatar_renderer(
    engine: str,
    listen_video: Path,
    speak_video: Path,
    portrait_path: Path,
    width: int,
    height: int,
    fps: int,
    *,
    twin_id: str = "default",
    shared_flashhead_model: FlashHeadSharedModel | None = None,
) -> AvatarRenderer:
    """Instantiate an isolated per-session avatar renderer using shared heavy GPU weights where applicable."""
    if engine == "loop_preview":
        return LoopPreviewRenderer(listen_video, speak_video, width=width, height=height, fps=fps)
    if engine == "flashhead":
        model = shared_flashhead_model or FlashHeadSharedModel(
            repo_dir=Path(os.getenv("FLASHHEAD_REPO_DIR", "./third_party/SoulX-FlashHead")),
            ckpt_dir=Path(os.getenv("FLASHHEAD_CKPT_DIR", "./models/SoulX-FlashHead-1_3B")),
            wav2vec_dir=Path(os.getenv("WAV2VEC_DIR", "./models/wav2vec2-base-960h")),
            model_type=os.getenv("FLASHHEAD_MODEL_TYPE", "lite"),
        )
        return SoulXFlashHeadRenderer(
            shared_model=model,
            portrait_path=portrait_path,
            listen_video=listen_video,
            width=width,
            height=height,
            fps=fps,
        )
    if engine == "musetalk":
        return MuseTalk15Renderer(
            repo_dir=Path(os.getenv("MUSETALK_REPO_DIR", "./third_party/MuseTalk")),
            listen_video=listen_video,
            speak_video=speak_video,
            avatar_id=twin_id,
            width=width,
            height=height,
            fps=fps,
        )
    raise ValueError(f"Unknown AVATAR_ENGINE: {engine}")
