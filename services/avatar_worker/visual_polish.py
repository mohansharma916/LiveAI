"""Natural studio background matting, edge de-blurring, and lifelike human idle synthesis."""

from __future__ import annotations

import logging
import math
import os
import threading
from typing import Any

import numpy as np

logger = logging.getLogger("avatar_visual_polish")

_LEFT_EYE_UPPER = (158, 159, 160)
_LEFT_EYE_LOWER = (144, 145, 153)
_RIGHT_EYE_UPPER = (385, 386, 387)
_RIGHT_EYE_LOWER = (373, 374, 380)


def env_flag(name: str, default: bool) -> bool:
    """Read boolean environment flag cleanly."""
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _try_import_cv2() -> Any | None:
    try:
        import cv2  # type: ignore

        return cv2
    except ImportError:
        return None


def _try_import_mediapipe() -> Any | None:
    try:
        import mediapipe as mp  # type: ignore

        if hasattr(mp, "solutions"):
            return mp
        return None
    except ImportError:
        return None


def build_studio_backdrop(height: int, width: int) -> np.ndarray:
    """Build a natural mid-slate studio portrait spotlight gradient as float32 (H, W, 3)."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    cx = width * 0.50
    cy = height * 0.38
    rx = max(1.0, width * 0.58)
    ry = max(1.0, height * 0.60)
    dist = np.sqrt(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2)
    radial = np.clip(1.0 - 0.50 * np.power(dist, 1.12), 0.28, 1.0)
    # Natural neutral charcoal-slate studio fill matching soft indoor lighting without harsh rim contrast.
    r = 34.0 + 44.0 * radial
    g = 39.0 + 48.0 * radial
    b = 49.0 + 56.0 * radial
    return np.stack([r, g, b], axis=-1).astype(np.float32)


def _is_non_natural_or_tiny(rgb: np.ndarray) -> bool:
    """Return True for synthetic tiny unit-test frames or near-uniform graphics."""
    h, w = rgb.shape[:2]
    if min(h, w) < 64:
        return True
    return float(np.std(rgb.astype(np.float32))) < 4.0


class StudioBackgroundCleaner:
    """Halo-free studio foreground matte and facial clarity restorer for portrait and live video."""

    def __init__(self, width: int, height: int, *, enabled: bool | None = None) -> None:
        self.width = width
        self.height = height
        self._enabled = env_flag("AVATAR_CLEAN_BACKGROUND", True) if enabled is None else enabled
        self._cv2 = _try_import_cv2() if self._enabled else None
        self._mp = _try_import_mediapipe() if self._enabled else None
        self._seg: Any | None = None
        self._lock = threading.Lock()
        self._prev_mask: np.ndarray | None = None
        self._backdrop = build_studio_backdrop(height, width)
        self._active_checked = False
        self._is_human_scene = False

    @property
    def active(self) -> bool:
        return bool(self._enabled and self._cv2 is not None and self._mp is not None)

    def _ensure_segmenter(self) -> Any | None:
        if not self.active:
            return None
        if self._seg is None:
            self._seg = self._mp.solutions.selfie_segmentation.SelfieSegmentation(model_selection=1)
        return self._seg

    def reset_temporal(self) -> None:
        self._prev_mask = None

    def close(self) -> None:
        with self._lock:
            if self._seg is not None:
                try:
                    self._seg.close()
                except (RuntimeError, OSError, ValueError) as exc:
                    logger.debug("Ignoring segmentation close error: %s", exc)
                self._seg = None
            self._prev_mask = None

    def _segment_mask(self, rgb: np.ndarray) -> np.ndarray | None:
        cv2 = self._cv2
        if cv2 is None:
            return None
        h, w = rgb.shape[:2]
        if h != self.height or w != self.width:
            rgb = cv2.resize(rgb, (self.width, self.height), interpolation=cv2.INTER_AREA)

        small = cv2.resize(rgb, (256, 256), interpolation=cv2.INTER_AREA) if min(self.height, self.width) > 256 else rgb
        with self._lock:
            seg = self._ensure_segmenter()
            if seg is None:
                return None
            res = seg.process(small)
        raw_mask = getattr(res, "segmentation_mask", None)
        if raw_mask is None:
            return None

        mask = raw_mask.astype(np.float32)
        if mask.shape != (self.height, self.width):
            mask = cv2.resize(mask, (self.width, self.height), interpolation=cv2.INTER_LINEAR)

        fg_frac = float((mask > 0.5).mean())
        if fg_frac < 0.08 or fg_frac > 0.96:
            return None
        return mask

    def _apply_matte(self, rgb: np.ndarray, mask: np.ndarray) -> np.ndarray:
        cv2 = self._cv2
        if rgb.shape[:2] != (self.height, self.width):
            rgb = cv2.resize(rgb, (self.width, self.height), interpolation=cv2.INTER_AREA)

        # Gentle feather without biting inward into wispy hair/ears (prevents sharp sticker cutout edges).
        alpha = np.clip((mask - 0.16) / 0.72, 0.0, 1.0)
        alpha = cv2.GaussianBlur(alpha, (0, 0), 2.2)

        core = (mask > 0.82).astype(np.float32)
        dilate_k = max(5, (min(self.height, self.width) // 90) | 1)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dilate_k, dilate_k))
        core_rgb = rgb.astype(np.float32) * core[..., None]
        dil_w = np.maximum(cv2.dilate(core, kernel), 1e-4)[..., None]
        edge_fill = cv2.dilate(core_rgb, kernel) / dil_w

        border = np.clip((0.88 - alpha) / 0.80, 0.0, 1.0) * (alpha > 0.02)
        fg_rgb = rgb.astype(np.float32) * (1.0 - border[..., None]) + edge_fill * border[..., None]

        alpha3 = alpha[..., None]
        comp = np.clip(fg_rgb * alpha3 + self._backdrop * (1.0 - alpha3), 0.0, 255.0).astype(np.uint8)

        # Subtle clarity boost strictly on interior face/foreground so eyes and glasses stay crisp.
        blur = cv2.GaussianBlur(comp, (0, 0), 1.0)
        sharpened = cv2.addWeighted(comp, 1.24, blur, -0.24, 0)
        fg_int = np.clip((alpha - 0.72) / 0.28, 0.0, 1.0)[..., None]
        return np.clip(comp * (1.0 - fg_int) + sharpened * fg_int, 0.0, 255.0).astype(np.uint8)

    def _frame_bust_closeup(self, rgb: np.ndarray, target_face_frac: float = 0.40) -> np.ndarray:
        """Gently re-frame wide torso webcams into bust-and-shoulders framing for 2x sharper face latents."""
        if not env_flag("AVATAR_NATURAL_FRAMING", True) or self._cv2 is None:
            return rgb
        lm = _compute_face_landmarks(rgb)
        if not lm:
            return rgb
        h, w = rgb.shape[:2]
        xs = [float(p.x) for p in lm]
        ys = [float(p.y) for p in lm]
        face_w = max(1e-4, max(xs) - min(xs))
        if face_w >= 0.35 or face_w <= 0.08:
            return rgb
        crop_side = max(min(h, w) // 2, min(min(h, w), round((face_w * w) / target_face_frac)))
        if crop_side >= round(min(h, w) * 0.90):
            return rgb
        cx = 0.5 * (min(xs) + max(xs)) * w
        cy = 0.5 * (min(ys) + max(ys)) * h
        x1 = max(0, min(w - crop_side, round(cx - 0.5 * crop_side)))
        # Keep top hair headroom cleanly above head while holding upper shoulders/collar in bottom edge.
        y1 = max(0, min(h - crop_side, round(cy - 0.44 * crop_side)))
        cropped = rgb[y1 : y1 + crop_side, x1 : x1 + crop_side]
        return self._cv2.resize(cropped, (self.width, self.height), interpolation=self._cv2.INTER_LANCZOS4)

    def clean_portrait(self, rgb: np.ndarray) -> np.ndarray:
        """Frame & clean webcam background on a portrait; passes synthetic graphics through untouched."""
        if not self.active or _is_non_natural_or_tiny(rgb):
            return rgb
        framed = self._frame_bust_closeup(rgb)
        mask = self._segment_mask(framed)
        if mask is None:
            self._active_checked = True
            self._is_human_scene = False
            return rgb
        self._active_checked = True
        self._is_human_scene = True
        return self._apply_matte(framed, mask)

    def clean_frame(self, rgb: np.ndarray) -> np.ndarray:
        """Temporally smoothed per-frame studio matte preventing background blur/shimmer bleed onto face."""
        if not self.active or _is_non_natural_or_tiny(rgb):
            return rgb
        if self._active_checked and not self._is_human_scene:
            return rgb
        mask = self._segment_mask(rgb)
        if mask is None:
            if not self._active_checked:
                self._active_checked = True
                self._is_human_scene = False
            return rgb
        self._active_checked = True
        self._is_human_scene = True

        if self._prev_mask is not None and self._prev_mask.shape == mask.shape:
            mask = 0.72 * mask + 0.28 * self._prev_mask
        self._prev_mask = mask
        return self._apply_matte(rgb, mask)


def analyze_face_sequence(frames_rgb: list[np.ndarray]) -> dict[str, Any] | None:
    """Measure per-frame normalized inner-lip aperture, eye aperture, and pose via FaceMesh."""
    if not frames_rgb or _is_non_natural_or_tiny(frames_rgb[0]):
        return None
    mp = _try_import_mediapipe()
    if mp is None:
        return None

    try:
        mesh = mp.solutions.face_mesh.FaceMesh(
            static_image_mode=len(frames_rgb) == 1,
            max_num_faces=1,
            refine_landmarks=True,
        )
    except (RuntimeError, OSError, ValueError, TypeError) as exc:
        logger.debug("FaceMesh init failed for calm clip analysis: %s", exc)
        return None

    mouth_gaps: list[float] = []
    eye_gaps: list[float] = []
    smile_lifts: list[float] = []
    nose_xs: list[float] = []
    nose_ys: list[float] = []
    detected = 0
    try:
        for frame in frames_rgb:
            res = mesh.process(frame)
            if not res.multi_face_landmarks:
                mouth_gaps.append(float("inf"))
                eye_gaps.append(0.0)
                smile_lifts.append(0.0)
                continue
            detected += 1
            lm = res.multi_face_landmarks[0].landmark
            face_h = abs(lm[152].y - lm[10].y) + 1e-6
            mouth_gaps.append(abs(lm[14].y - lm[13].y) / face_h)
            eye_l = abs(lm[145].y - lm[159].y) / face_h
            eye_r = abs(lm[374].y - lm[386].y) / face_h
            eye_gaps.append(0.5 * (eye_l + eye_r))
            mouth_cy = 0.5 * (lm[13].y + lm[14].y)
            corners_y = 0.5 * (lm[61].y + lm[291].y)
            smile_lifts.append((mouth_cy - corners_y) / face_h)
            nose_xs.append(float(lm[1].x))
            nose_ys.append(float(lm[1].y))
    finally:
        mesh.close()

    if detected < max(1, len(frames_rgb) // 2):
        return None
    head_shift = max(
        (max(nose_xs) - min(nose_xs)) if nose_xs else 0.0,
        (max(nose_ys) - min(nose_ys)) if nose_ys else 0.0,
    )
    return {
        "mouth_gaps": mouth_gaps,
        "eye_gaps": eye_gaps,
        "smile_lifts": smile_lifts,
        "head_shift": head_shift,
        "detected": detected,
    }


def find_closed_mouth_run(
    mouth_gaps: list[float],
    *,
    max_gap: float = 0.015,
    min_run: int = 15,
) -> tuple[int, int] | None:
    """Return (start_idx, end_idx_inclusive) of longest contiguous closed-mouth clip."""
    best_start, best_end, best_len = -1, -1, 0
    run_start = -1
    for idx, gap in enumerate(mouth_gaps):
        if gap <= max_gap:
            if run_start < 0:
                run_start = idx
        elif run_start >= 0:
            if idx - run_start > best_len:
                best_len = idx - run_start
                best_start, best_end = run_start, idx - 1
            run_start = -1
    if run_start >= 0 and (len(mouth_gaps) - run_start) > best_len:
        best_len = len(mouth_gaps) - run_start
        best_start, best_end = run_start, len(mouth_gaps) - 1

    if best_len < min_run or best_start < 0:
        return None
    return best_start, best_end


def select_best_closed_portrait_index(frames_rgb: list[np.ndarray], sharpness: np.ndarray | None = None) -> int | None:
    """Pick the calmest, sharpest, closed-mouth eyes-open frame index using FaceMesh."""
    metrics = analyze_face_sequence(frames_rgb)
    if metrics is None:
        return None
    mouth_gaps: list[float] = metrics["mouth_gaps"]
    eye_gaps: list[float] = metrics["eye_gaps"]
    smile_lifts: list[float] = metrics["smile_lifts"]

    valid = [i for i, g in enumerate(mouth_gaps) if g < 1.0]
    if not valid:
        return None

    med_eye = float(np.median([eye_gaps[i] for i in valid]))
    best_idx = valid[0]
    best_score = -1e9
    for idx in valid:
        sharp = float(sharpness[idx]) if sharpness is not None and idx < len(sharpness) else 0.0
        eye_open_bonus = 40.0 if eye_gaps[idx] >= med_eye * 0.85 else -80.0
        mouth_penalty = 800.0 * mouth_gaps[idx]
        smile_bonus = 60.0 * max(-0.02, min(0.04, smile_lifts[idx]))
        score = sharp + eye_open_bonus + smile_bonus - mouth_penalty
        if score > best_score:
            best_score = score
            best_idx = idx
    return best_idx


def _blink_envelope(t_sec: float, blink_centers: tuple[float, ...], half_width: float = 0.13) -> float:
    """Smooth human blink envelope in [0.0, 1.0] peaking sharply then easing open."""
    val = 0.0
    for c in blink_centers:
        d = t_sec - c
        if abs(d) <= half_width:
            norm = abs(d) / half_width
            # Slightly faster eyelid drop than release for natural human timing
            if d < 0.0:
                norm = min(1.0, norm * 1.15)
            phase = 0.5 * (1.0 + math.cos(math.pi * norm))
            val = max(val, phase * phase)
    return float(val)


def _compute_face_landmarks(portrait_rgb: np.ndarray) -> list[Any] | None:
    mp = _try_import_mediapipe()
    if mp is None or _is_non_natural_or_tiny(portrait_rgb):
        return None
    try:
        mesh = mp.solutions.face_mesh.FaceMesh(static_image_mode=True, max_num_faces=1, refine_landmarks=True)
        res = mesh.process(portrait_rgb)
        mesh.close()
        if res.multi_face_landmarks:
            return list(res.multi_face_landmarks[0].landmark)
    except (RuntimeError, OSError, ValueError, TypeError) as exc:
        logger.debug("FaceMesh landmark extraction failed: %s", exc)
        return None
    return None


def _warp_eye_and_warmth_fields(
    lm: list[Any],
    height: int,
    width: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Precompute dense displacement fields (H, W) for full eyelid blink + gentle approachable smile."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    blink_dy = np.zeros((height, width), dtype=np.float32)
    smile_dx = np.zeros((height, width), dtype=np.float32)
    smile_dy = np.zeros((height, width), dtype=np.float32)

    def _pt(idx: int) -> np.ndarray:
        return np.array([lm[idx].x * width, lm[idx].y * height], dtype=np.float32)

    for upper_ids, lower_ids in ((_LEFT_EYE_UPPER, _LEFT_EYE_LOWER), (_RIGHT_EYE_UPPER, _RIGHT_EYE_LOWER)):
        u = np.mean([_pt(i) for i in upper_ids], axis=0)
        l = np.mean([_pt(i) for i in lower_ids], axis=0)
        eye_w = max(10.0, abs(float(_pt(upper_ids[-1])[0] - _pt(upper_ids[0])[0])) * 2.8)
        eye_h = max(4.0, abs(float(l[1] - u[1])))
        cx = 0.5 * float(u[0] + l[0])
        wx = np.exp(-2.2 * ((xx - cx) / (eye_w * 0.65)) ** 2)
        wy = np.exp(-1.5 * ((yy - (u[1] + 0.35 * eye_h)) / (eye_h * 1.45)) ** 2)
        mask_eye = wx * wy * (yy >= u[1] - eye_h * 1.2) * (yy <= l[1] + eye_h * 0.6)
        blink_dy -= (eye_h * 1.35) * mask_eye

    # Only add subtle warm corner lift if resting mouth isn't already smiling strongly.
    face_h = abs(lm[152].y - lm[10].y) + 1e-6
    smile_lift = ((lm[13].y + lm[14].y) * 0.5 - (lm[61].y + lm[291].y) * 0.5) / face_h
    if smile_lift < 0.015:
        for corner_idx, sign_x in ((61, -1.0), (291, 1.0)):
            c = _pt(corner_idx)
            rad = width * 0.048
            wc = np.exp(-2.2 * (((xx - c[0]) / rad) ** 2 + ((yy - c[1]) / (rad * 0.85)) ** 2))
            smile_dy += (height * 0.0062) * wc
            smile_dx -= sign_x * (width * 0.0032) * wc

    return xx, yy, blink_dy, np.stack([smile_dx, smile_dy], axis=0)


def crossfade_loop_frames(
    frames: list[bytes],
    width: int,
    height: int,
    *,
    blend_len: int = 10,
) -> list[bytes]:
    """Blend tail frames smoothly into head frames so forward loops never snap or reverse-nod."""
    n = len(frames)
    if n < 2 * blend_len or blend_len < 2:
        return frames
    arr = [
        np.frombuffer(f, dtype=np.uint8).reshape((height, width, 3)).astype(np.float32)
        for f in frames
    ]
    out: list[np.ndarray] = [arr[i] for i in range(blend_len, n - blend_len)]
    for i in range(blend_len):
        alpha = 0.5 * (1.0 - math.cos(math.pi * (i + 1) / (blend_len + 1)))
        blended = arr[n - blend_len + i] * (1.0 - alpha) + arr[i] * alpha
        out.append(np.clip(blended, 0.0, 255.0).astype(np.uint8))
    return [np.ascontiguousarray(f, dtype=np.uint8).tobytes() for f in out]


def synthesize_human_idle_frames(
    portrait_rgb: np.ndarray,
    *,
    fps: int = 25,
    duration_sec: float = 3.2,
) -> list[bytes]:
    """Create a calm non-nodding human idle loop (gentle blinks + breathing) anchored to frame 0."""
    h, w = portrait_rgb.shape[:2]
    if _is_non_natural_or_tiny(portrait_rgb):
        return [np.ascontiguousarray(portrait_rgb, dtype=np.uint8).tobytes()]

    total_frames = max(25, round(fps * duration_sec))
    cv2 = _try_import_cv2()
    lm = _compute_face_landmarks(portrait_rgb) if cv2 is not None else None
    if cv2 is not None and lm is not None:
        xx, yy, blink_dy, smile_dxy = _warp_eye_and_warmth_fields(lm, h, w)
        smile_dx, smile_dy = smile_dxy[0], smile_dxy[1]
        blink_centers = (duration_sec * 0.25, duration_sec * 0.78)
        frames_out: list[bytes] = []
        for idx in range(total_frames):
            t_sec = idx / max(1, fps)
            phase = 2.0 * math.pi * idx / total_frames
            breath = 0.5 * (1.0 - math.cos(phase))
            blink = _blink_envelope(t_sec, blink_centers, half_width=0.11)
            warm = 0.35 + 0.45 * breath

            # Subtle chest breathing only (zero sideways or nodding head oscillation).
            scale = 1.0 + 0.0024 * breath
            shift_y = -h * 0.0018 * breath
            anchor_y = h * 0.80
            anchor_x = w * 0.50

            map_x = (xx - anchor_x) / scale + anchor_x + warm * smile_dx
            map_y = (yy - anchor_y) / scale + anchor_y - shift_y + 0.85 * blink * blink_dy + warm * smile_dy
            warped = cv2.remap(
                portrait_rgb,
                np.clip(map_x, 0, w - 1).astype(np.float32),
                np.clip(map_y, 0, h - 1).astype(np.float32),
                interpolation=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_REFLECT_101,
            )
            frames_out.append(np.ascontiguousarray(warped, dtype=np.uint8).tobytes())
        return frames_out

    # Smooth sub-pixel affine breathing fallback when cv2/FaceMesh are unavailable.
    from PIL import Image

    resample = getattr(getattr(Image, "Resampling", Image), "BILINEAR", Image.BILINEAR)
    affine = getattr(getattr(Image, "Transform", Image), "AFFINE", 0)
    base_img = Image.fromarray(portrait_rgb.astype(np.uint8), mode="RGB")
    frames_out = []
    cx, cy = w * 0.5, h * 0.80
    for idx in range(total_frames):
        phase = 2.0 * math.pi * idx / total_frames
        breath = 0.5 * (1.0 - math.cos(phase))
        if breath < 1e-4:
            frames_out.append(np.ascontiguousarray(portrait_rgb, dtype=np.uint8).tobytes())
            continue
        inv_scale = 1.0 / (1.0 + 0.003 * breath)
        shift_y = h * 0.0025 * breath
        warped = base_img.transform(
            (w, h),
            affine,
            (inv_scale, 0.0, cx * (1.0 - inv_scale), 0.0, inv_scale, cy * (1.0 - inv_scale) + shift_y),
            resample=resample,
        )
        frames_out.append(np.ascontiguousarray(np.asarray(warped, dtype=np.uint8)).tobytes())
    return frames_out


def ensure_human_blinks_on_clip(
    frames_rgb: list[np.ndarray],
    *,
    fps: int = 25,
) -> list[bytes]:
    """Inject natural human eye blink & warmth if a real calm listen clip is steady/unblinking."""
    if not frames_rgb:
        return []
    if len(frames_rgb) == 1:
        return synthesize_human_idle_frames(frames_rgb[0], fps=fps)

    cv2 = _try_import_cv2()
    metrics = analyze_face_sequence(frames_rgb) if cv2 is not None else None
    if cv2 is None or metrics is None:
        return [np.ascontiguousarray(f, dtype=np.uint8).tobytes() for f in frames_rgb]

    eye_gaps = [g for g in metrics["eye_gaps"] if g > 0.0]
    already_blinks = bool(eye_gaps and (min(eye_gaps) / max(1e-6, max(eye_gaps))) < 0.74)
    lm = _compute_face_landmarks(frames_rgb[0])
    if already_blinks or lm is None:
        return [np.ascontiguousarray(f, dtype=np.uint8).tobytes() for f in frames_rgb]

    h, w = frames_rgb[0].shape[:2]
    xx, yy, blink_dy, smile_dxy = _warp_eye_and_warmth_fields(lm, h, w)
    smile_dx, smile_dy = smile_dxy[0], smile_dxy[1]
    dur = len(frames_rgb) / max(1, fps)
    blink_center = dur * 0.45
    out: list[bytes] = []
    for idx, frame in enumerate(frames_rgb):
        t_sec = idx / max(1, fps)
        blink = _blink_envelope(t_sec, (blink_center,))
        warm = 0.45 + 0.35 * math.sin(math.pi * idx / max(1, len(frames_rgb) - 1))
        map_x = np.clip(xx + warm * smile_dx, 0, w - 1).astype(np.float32)
        map_y = np.clip(yy + blink * blink_dy + warm * smile_dy, 0, h - 1).astype(np.float32)
        warped = cv2.remap(
            frame,
            map_x,
            map_y,
            interpolation=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REFLECT_101,
        )
        out.append(np.ascontiguousarray(warped, dtype=np.uint8).tobytes())
    return out
