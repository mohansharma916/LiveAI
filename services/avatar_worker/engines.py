"""Pluggable Digital Twin avatar rendering engines with per-session state & A/V alignment."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import tempfile
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from services.avatar_worker.visual_polish import (
    StudioBackgroundCleaner,
    analyze_face_sequence,
    crossfade_loop_frames,
    ensure_human_blinks_on_clip,
    env_flag,
    find_closed_mouth_run,
    synthesize_human_idle_frames,
)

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


def _resize_rgb_array_np(frame: np.ndarray, width: int, height: int) -> np.ndarray:
    """Resize uint8 HxWx3 RGB array to uint8 (height, width, 3) using Lanczos4."""
    if frame.shape[0] == height and frame.shape[1] == width:
        return np.ascontiguousarray(frame, dtype=np.uint8)
    try:
        import cv2  # type: ignore

        resized = cv2.resize(frame, (width, height), interpolation=cv2.INTER_LANCZOS4)
        return np.ascontiguousarray(resized, dtype=np.uint8)
    except ImportError:
        from PIL import Image

        resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.BICUBIC)
        img = Image.fromarray(frame.astype(np.uint8), mode="RGB").resize((width, height), resample)
        return np.ascontiguousarray(np.asarray(img, dtype=np.uint8))


def _resize_rgb_array(frame: np.ndarray, width: int, height: int) -> bytes:
    """Resize uint8 HxWx3 RGB array to contiguous (height, width, 3) raw bytes."""
    return _resize_rgb_array_np(frame, width, height).tobytes()


def _select_calm_idle_frames(
    frames: list[bytes],
    width: int,
    height: int,
    *,
    mouth_diff_threshold: float | None = None,
) -> tuple[list[bytes], bool]:
    """Filter out talking mouth frames from listen_video so idle never moves lips on silence."""
    if len(frames) <= 2:
        return frames, True

    if mouth_diff_threshold is None and min(width, height) >= 64:
        frames_rgb = [np.frombuffer(f, dtype=np.uint8).reshape((height, width, 3)) for f in frames]
        metrics = analyze_face_sequence(frames_rgb)
        if metrics is not None:
            run = find_closed_mouth_run(
                metrics["mouth_gaps"],
                max_gap=float(os.getenv("IDLE_MOUTH_GAP_THRESHOLD", "0.012")),
                min_run=min(len(frames), max(12, len(frames) // 4)),
            )
            if run is not None:
                seg_rgb = frames_rgb[run[0] : run[1] + 1]
                seg_metrics = analyze_face_sequence(seg_rgb) if len(seg_rgb) < len(frames_rgb) else metrics
                max_shift = float(os.getenv("IDLE_MAX_HEAD_SHIFT", "0.016"))
                if seg_metrics is not None and float(seg_metrics.get("head_shift", 0.0)) <= max_shift:
                    return frames[run[0] : run[1] + 1], True
                return [frames[run[0]]], False

    threshold = (
        mouth_diff_threshold
        if mouth_diff_threshold is not None
        else float(os.getenv("IDLE_MOUTH_DIFF_THRESHOLD", "1.6"))
    )
    y1, y2 = int(height * 0.48), max(int(height * 0.80), int(height * 0.48) + 1)
    x1, x2 = int(width * 0.30), max(int(width * 0.70), int(width * 0.30) + 1)
    rois = [
        np.frombuffer(f, dtype=np.uint8).reshape((height, width, 3))[y1:y2, x1:x2].astype(np.float32)
        for f in frames
    ]
    deltas = [float(np.mean(np.abs(rois[i + 1] - rois[i]))) for i in range(len(rois) - 1)]
    if max(deltas) <= threshold:
        return frames, True

    win_len = min(len(frames), max(12, len(frames) // 3))
    if win_len >= 2 and win_len < len(frames):
        best_start = 0
        best_mean = float("inf")
        for start in range(len(frames) - win_len + 1):
            win_mean = float(np.mean(deltas[start : start + win_len - 1]))
            if win_mean < best_mean:
                best_mean = win_mean
                best_start = start
        win_deltas = deltas[best_start : best_start + win_len - 1]
        if win_deltas and max(win_deltas) <= threshold:
            return frames[best_start : best_start + win_len], True

    # Entire clip had mouth movement; hold the single calmest frame instead of mouthing on silence.
    per_frame_motion = [
        deltas[0] if i == 0 else deltas[-1] if i == len(frames) - 1 else 0.5 * (deltas[i - 1] + deltas[i])
        for i in range(len(frames))
    ]
    calmest_idx = int(np.argmin(per_frame_motion))
    logger.warning(
        "listen_video contains mouth motion (max_delta=%.2f > %.2f); holding calmest idle frame #%d",
        max(deltas),
        threshold,
        calmest_idx,
    )
    return [frames[calmest_idx]], False


def _load_portrait_rgb(portrait_path: Path, width: int, height: int) -> tuple[np.ndarray, bool]:
    """Load portrait PNG as uint8 RGB array fit/cropped to (height, width, 3), returning (arr, ok)."""
    try:
        from PIL import Image, ImageOps

        resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.BICUBIC)
        with Image.open(portrait_path) as img:
            fitted = ImageOps.fit(img.convert("RGB"), (width, height), method=resample)
            return np.ascontiguousarray(np.asarray(fitted, dtype=np.uint8)), True
    except (OSError, ImportError, ValueError, RuntimeError) as exc:
        logger.warning("Failed decoding portrait %s (%s); using synthetic neutral fallback.", portrait_path, exc)
        return np.full((height, width, 3), 24, dtype=np.uint8), False


def compute_face_crop_box(
    bbox_abs: tuple[float, float, float, float],
    img_w: int,
    img_h: int,
    *,
    ratio: float = 2.4,
    max_face_width_frac: float = 0.58,
    max_crop_frac: float = 0.90,
) -> tuple[int, int, int, int] | None:
    """Compute square head+neck crop box inside (img_w, img_h), or None if crop isn't needed."""
    x1, y1, x2, y2 = bbox_abs
    face_w = max(1.0, float(x2 - x1))
    if face_w / max(1, img_w) >= max_face_width_frac:
        return None
    side = min(img_w, img_h, max(256, round(face_w * ratio)))
    if side / max(1, min(img_w, img_h)) >= max_crop_frac:
        return None
    cx = 0.5 * (x1 + x2)
    cy = 0.5 * (y1 + y2)
    nx1 = round(cx - 0.5 * side)
    ny1 = round(cy - 0.55 * side)
    nx1 = max(0, min(img_w - side, nx1))
    ny1 = max(0, min(img_h - side, ny1))
    return nx1, ny1, nx1 + side, ny1 + side


def build_feather_alpha_mask(width: int, height: int, *, inner_r: float = 0.72, outer_r: float = 0.96) -> np.ndarray:
    """Build smooth cosine-feathered elliptical mask (H, W, 1) float32 in [0.0, 1.0]."""
    ys = (np.arange(height, dtype=np.float32) + 0.5) / max(1, height) - 0.5
    xs = (np.arange(width, dtype=np.float32) + 0.5) / max(1, width) - 0.5
    gy, gx = np.meshgrid(ys * 2.0, xs * 2.0, indexing="ij")
    r = np.sqrt(gx * gx + gy * gy)
    t = np.clip((r - inner_r) / max(1e-4, outer_r - inner_r), 0.0, 1.0)
    alpha = 0.5 * (1.0 + np.cos(np.pi * t))
    return alpha.astype(np.float32)[:, :, None]


@dataclass
class FaceCompositeSpec:
    """Smooth feathered composite mapping high-density FlashHead face output onto full-res portrait."""

    base_rgb: np.ndarray
    crop_box: tuple[int, int, int, int]
    alpha: np.ndarray
    inv_alpha: np.ndarray
    crop_portrait_path: Path

    def compose(self, generated_rgb: np.ndarray) -> bytes:
        x1, y1, x2, y2 = self.crop_box
        patch = _resize_rgb_array_np(generated_rgb, x2 - x1, y2 - y1).astype(np.float32)
        bg = self.base_rgb[y1:y2, x1:x2].astype(np.float32)
        blended = np.clip(patch * self.alpha + bg * self.inv_alpha, 0.0, 255.0).astype(np.uint8)
        out = self.base_rgb.copy()
        out[y1:y2, x1:x2] = blended
        return out.tobytes()


def build_face_composite_spec(
    *,
    portrait_path: Path,
    base_rgb: np.ndarray,
    crop_ratio: float = 2.4,
    face_detector: Any | None = None,
) -> FaceCompositeSpec | None:
    """Create FaceCompositeSpec when face detection succeeds and a tighter crop increases face pixels."""
    if face_detector is None:
        try:
            from flash_head.utils.cpu_face_handler import CPUFaceHandler  # type: ignore

            face_detector = CPUFaceHandler()
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            logger.debug("CPUFaceHandler unavailable for smart face composite: %s", exc)
            return None

    try:
        boxes, _ = face_detector(base_rgb)
    except (OSError, RuntimeError, ValueError, TypeError) as exc:
        logger.warning("Face detection failed during smart composite setup: %s", exc)
        return None
    if boxes is None or len(boxes) == 0:
        return None

    ih, iw = base_rgb.shape[:2]
    b0 = boxes[0]
    bbox_abs = (float(b0[0]) * iw, float(b0[1]) * ih, float(b0[2]) * iw, float(b0[3]) * ih)
    crop_box = compute_face_crop_box(bbox_abs, iw, ih, ratio=crop_ratio)
    if crop_box is None:
        return None

    cx1, cy1, cx2, cy2 = crop_box
    crop_512 = _resize_rgb_array_np(base_rgb[cy1:cy2, cx1:cx2], 512, 512)
    crop_path = portrait_path.parent / f".flashhead_crop_{cx1}_{cy1}_{cx2}_{cy2}.png"
    try:
        from PIL import Image

        Image.fromarray(crop_512, mode="RGB").save(crop_path)
    except OSError:
        fd, tmp_name = tempfile.mkstemp(prefix="flashhead_crop_", suffix=".png")
        os.close(fd)
        crop_path = Path(tmp_name)
        from PIL import Image

        Image.fromarray(crop_512, mode="RGB").save(crop_path)

    alpha = build_feather_alpha_mask(cx2 - cx1, cy2 - cy1)
    return FaceCompositeSpec(
        base_rgb=base_rgb,
        crop_box=crop_box,
        alpha=alpha,
        inv_alpha=1.0 - alpha,
        crop_portrait_path=crop_path,
    )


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
        raw_listen = _decode_mp4_to_rgb_frames(listen_video, width, height, max_seconds=max_loop_seconds)
        calm_listen, self.idle_is_calm = _select_calm_idle_frames(raw_listen, width, height)
        if calm_listen and min(width, height) >= 64:
            calm_arr = [np.frombuffer(f, dtype=np.uint8).reshape((height, width, 3)).copy() for f in calm_listen]
            if env_flag("AVATAR_CLEAN_BACKGROUND", True):
                cleaner = StudioBackgroundCleaner(width, height)
                try:
                    if len(calm_arr) == 1:
                        calm_arr = [cleaner.clean_portrait(calm_arr[0])]
                    else:
                        calm_arr = [cleaner.clean_frame(f) for f in calm_arr]
                finally:
                    cleaner.close()
            if env_flag("AVATAR_HUMAN_IDLE", True):
                calm_listen = ensure_human_blinks_on_clip(calm_arr, fps=fps)
            else:
                calm_listen = [np.ascontiguousarray(f, dtype=np.uint8).tobytes() for f in calm_arr]
        if len(calm_listen) >= 24:
            self._listen_frames = crossfade_loop_frames(
                calm_listen,
                width,
                height,
                blend_len=min(10, len(calm_listen) // 3),
            )
        else:
            self._listen_frames = _build_pingpong_cycle(calm_listen)
        self._speak_frames = _build_pingpong_cycle(
            _decode_mp4_to_rgb_frames(speak_video, width, height, max_seconds=max_loop_seconds)
        )
        if not self._listen_frames:
            self._listen_frames = [self._synthetic_frame(speaking=False, energy=0.0)]
            self.idle_is_calm = False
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

    def _synthesize_tail_frames(self, real_audio: np.ndarray, padded_audio: np.ndarray) -> list[bytes]:
        """Synthesize partial flushed tail; subclasses may override to avoid polluting audio context with zeros."""
        _ = real_audio
        return self._synthesize_block_frames(padded_audio)

    def _on_utterance_flushed(self) -> None:
        """Reset continuity buffers after synthesizing the final flushed tail of an utterance."""

    def _drain_pending_blocks(
        self,
        *,
        flush: bool = False,
        reset_on_flush: bool = True,
    ) -> None:
        while len(self._audio_16k_buf) >= self._block_samples:
            block = self._audio_16k_buf[: self._block_samples]
            self._audio_16k_buf = self._audio_16k_buf[self._block_samples :]
            self._frame_queue.extend(self._synthesize_block_frames(block))

        if flush and len(self._audio_16k_buf) > 0:
            missing_slices = max(1, len(self._pending_pcm_slices) - len(self._frame_queue))
            padded = np.zeros(self._block_samples, dtype=np.float32)
            tail_len = min(len(self._audio_16k_buf), self._block_samples)
            real_tail = self._audio_16k_buf[:tail_len].copy()
            padded[:tail_len] = real_tail
            self._audio_16k_buf = np.zeros(0, dtype=np.float32)
            tail_frames = self._synthesize_tail_frames(real_tail, padded)
            self._frame_queue.extend(tail_frames[:missing_slices])
            if reset_on_flush:
                self._on_utterance_flushed()
        elif flush and reset_on_flush:
            self._on_utterance_flushed()

    def drain_pending_tail(self) -> list[tuple[bytes, bytes]]:
        """Flush buffered partial speech frames during inter-sentence TTS gaps without resetting motion."""
        if not self._pending_pcm_slices and len(self._audio_16k_buf) == 0:
            return []
        self._drain_pending_blocks(flush=True, reset_on_flush=False)
        pairs: list[tuple[bytes, bytes]] = []
        while self._frame_queue and self._pending_pcm_slices:
            pairs.append((self._frame_queue.popleft(), self._pending_pcm_slices.popleft()))
        return pairs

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

    def next_idle_frame(self) -> bytes:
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
        return self.next_idle_frame(), b"\x00" * len(pcm_s16le)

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
        self._idle_cache: dict[tuple[str, int, int], list[bytes]] = {}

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
        self._base_portrait_rgb, portrait_loaded = _load_portrait_rgb(self._portrait_path, width, height)
        self._per_frame_matte = env_flag("AVATAR_PER_FRAME_MATTE", False)
        self._bg_cleaner = StudioBackgroundCleaner(width, height) if portrait_loaded else None
        self._studio_portrait_path: Path | None = None
        if portrait_loaded and self._bg_cleaner is not None and self._bg_cleaner.active:
            cleaned = self._bg_cleaner.clean_portrait(self._base_portrait_rgb)
            if cleaned is not self._base_portrait_rgb:
                self._base_portrait_rgb = cleaned
                self._studio_portrait_path = self._save_studio_portrait(cleaned)
        self._portrait_frame_bytes = self._base_portrait_rgb.tobytes()

        smart_composite = os.getenv("FLASHHEAD_SMART_COMPOSITE", "false").lower() == "true"
        raw_face_crop = os.getenv("FLASHHEAD_USE_FACE_CROP", "false").lower() == "true"
        crop_ratio = float(os.getenv("FLASHHEAD_COMPOSITE_RATIO", "2.4"))
        self._composite_spec = (
            build_face_composite_spec(
                portrait_path=self._portrait_path,
                base_rgb=self._base_portrait_rgb,
                crop_ratio=crop_ratio,
            )
            if (portrait_loaded and smart_composite and not raw_face_crop)
            else None
        )
        base_portrait_input = self._studio_portrait_path or self._portrait_path
        self._active_portrait_input = (
            self._composite_spec.crop_portrait_path if self._composite_spec is not None else base_portrait_input
        )
        self._model.prepare_portrait(self._active_portrait_input)

        self._idle_fallback = LoopPreviewRenderer(
            listen_video=listen_video,
            speak_video=listen_video,
            width=width,
            height=height,
            fps=fps,
        )
        idle_mode = os.getenv("FLASHHEAD_IDLE_MODE", "auto").strip().lower()
        first_idle = self._idle_fallback._listen_frames[0]
        first_idle_rgb = np.frombuffer(first_idle, dtype=np.uint8).reshape((height, width, 3))
        pose_diff = float(
            np.mean(np.abs(first_idle_rgb.astype(np.float32) - self._base_portrait_rgb.astype(np.float32)))
        )
        use_portrait_idle = portrait_loaded and (
            idle_mode == "portrait"
            or not self._idle_fallback.idle_is_calm
            or len(self._idle_fallback._listen_frames) < 12
            or pose_diff > 14.0
        )
        self._use_portrait_idle = use_portrait_idle
        self._human_idle_frames = self._build_idle_frames(use_portrait_idle)
        self._idle_idx = 0

        self._audio_dq: deque[float] = deque(
            [0.0] * self._model.cached_audio_len, maxlen=self._model.cached_audio_len
        )
        default_chunk = int(os.getenv("FLASHHEAD_CHUNK_SAMPLES", str(self._model.chunk_samples)))
        self._init_session_queues(default_chunk)

    def _build_idle_frames(self, use_portrait_idle: bool) -> list[bytes]:
        if not use_portrait_idle:
            return self._idle_fallback._listen_frames
        if not env_flag("AVATAR_HUMAN_IDLE", True) or min(self.width, self.height) < 64:
            return [self._portrait_frame_bytes]

        if env_flag("AVATAR_NEURAL_IDLE", True) and self._composite_spec is None:
            neural = self._build_neural_idle_frames()
            if len(neural) >= 24:
                return neural
        return synthesize_human_idle_frames(
            self._base_portrait_rgb,
            fps=self.fps,
            duration_sec=3.2,
        )

    def _build_neural_idle_frames(self, blocks: int = 3) -> list[bytes]:
        """Generate natural anatomical blinks & breathing directly from FlashHead on silence."""
        if not isinstance(self._model, FlashHeadSharedModel):
            return []
        cache = getattr(self._model, "_idle_cache", None)
        cache_key = (str(self._active_portrait_input), self.width, self.height)
        if isinstance(cache, dict) and cache_key in cache:
            return cache[cache_key]

        silence_block = np.zeros(self._model.chunk_samples, dtype=np.float32)
        dq: deque[float] = deque(
            [0.0] * self._model.cached_audio_len, maxlen=self._model.cached_audio_len
        )
        raw_frames: list[bytes] = []
        try:
            self._model.reset_motion(self._active_portrait_input)
            for _ in range(blocks):
                dq.extend(silence_block.tolist())
                embeds = self._model.get_audio_embedding(
                    self._model.pipeline,
                    np.asarray(dq, dtype=np.float32),
                    self._model.audio_start_idx,
                    self._model.audio_end_idx,
                )
                out = self._model.run_pipeline(self._model.pipeline, embeds)
                out = out[self._model.motion_frames_num :]
                arr = out.detach().cpu().numpy() if hasattr(out, "detach") else np.asarray(out)
                if arr.dtype != np.uint8:
                    arr = np.clip(arr, 0, 255).astype(np.uint8)
                for frame in arr:
                    raw_frames.append(_resize_rgb_array(frame, self.width, self.height))
            self._model.reset_motion(self._active_portrait_input)
        except (RuntimeError, ValueError, TypeError) as exc:
            logger.debug("Neural silent idle fallback to portrait synthesis: %s", exc)
            return []

        if len(raw_frames) < 24 or len(set(raw_frames[: min(8, len(raw_frames))])) < 3:
            return []
        looped = crossfade_loop_frames(raw_frames, self.width, self.height, blend_len=10)
        if isinstance(cache, dict):
            cache[cache_key] = looped
        return looped

    def _save_studio_portrait(self, clean_rgb: np.ndarray) -> Path:
        """Persist studio-cleaned portrait next to twin portrait (or temp dir if read-only)."""
        from PIL import Image

        candidate = self._portrait_path.parent / f".studio_{self._portrait_path.stem}_{self.width}x{self.height}.png"
        try:
            Image.fromarray(clean_rgb, mode="RGB").save(candidate)
            return candidate
        except OSError:
            fd, tmp_name = tempfile.mkstemp(prefix="flashhead_studio_", suffix=".png")
            os.close(fd)
            path = Path(tmp_name)
            Image.fromarray(clean_rgb, mode="RGB").save(path)
            return path

    def next_idle_frame(self) -> bytes:
        frame = self._human_idle_frames[self._idle_idx % len(self._human_idle_frames)]
        self._idle_idx += 1
        return frame

    def close(self) -> None:
        if self._bg_cleaner is not None:
            self._bg_cleaner.close()

    def _synthesize_tail_frames(self, real_audio: np.ndarray, padded_audio: np.ndarray) -> list[bytes]:
        """Render padded tail without polluting permanent wav2vec sliding history with trailing zeros."""
        saved_dq = deque(self._audio_dq, maxlen=self._audio_dq.maxlen)
        frames = self._synthesize_block_frames(padded_audio)
        saved_dq.extend(real_audio.tolist())
        self._audio_dq = saved_dq
        return frames

    def _synthesize_block_frames(self, audio_block: np.ndarray) -> list[bytes]:
        self._model.prepare_portrait(self._active_portrait_input)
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
        if self._composite_spec is not None:
            return [self._composite_spec.compose(frame) for frame in arr]
        out_frames: list[bytes] = []
        for frame in arr:
            resized = _resize_rgb_array_np(frame, self.width, self.height)
            if self._per_frame_matte and self._bg_cleaner is not None and self._bg_cleaner.active:
                resized = self._bg_cleaner.clean_frame(resized)
            out_frames.append(resized.tobytes())
        return out_frames

    def _on_utterance_flushed(self) -> None:
        self._audio_dq = deque(
            [0.0] * self._model.cached_audio_len, maxlen=self._model.cached_audio_len
        )
        self._idle_idx = 0
        if self._bg_cleaner is not None:
            self._bg_cleaner.reset_temporal()
        self._model.reset_motion(self._active_portrait_input)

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
