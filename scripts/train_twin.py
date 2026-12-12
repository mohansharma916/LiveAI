#!/usr/bin/env python3
"""Prepare Digital Twin voice segments and MuseTalk 1.5 / SoulX-FlashHead readiness assets."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def slice_voice_segments(
    voice_wav: Path,
    segments_dir: Path,
    segment_sec: float = 5.0,
) -> list[Path]:
    """Slice a 1-min 24 kHz voice WAV into short 5s clips for GPT-SoVITS / reference pooling."""
    if not voice_wav.exists():
        raise FileNotFoundError(f"Voice WAV not found: {voice_wav}")
    segments_dir.mkdir(parents=True, exist_ok=True)
    out_pattern = segments_dir / "seg_%03d.wav"
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(voice_wav),
        "-f",
        "segment",
        "-segment_time",
        f"{segment_sec:.2f}",
        "-c",
        "copy",
        str(out_pattern),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg segment slicing failed: {proc.stderr}")
    return sorted(segments_dir.glob("seg_*.wav"))


def generate_musetalk_realtime_yaml(
    twin_id: str,
    speak_video: Path,
    out_yaml: Path,
    preparation: bool = True,
) -> Path:
    """Write a MuseTalk 1.5 realtime inference YAML pointing to the twin's 25 fps speaking video."""
    out_yaml.parent.mkdir(parents=True, exist_ok=True)
    content = (
        f"{twin_id}:\n"
        f"  preparation: {'True' if preparation else 'False'}\n"
        f"  bbox_shift: 0\n"
        f"  video_path: \"{speak_video.resolve()}\"\n"
    )
    out_yaml.write_text(content, encoding="utf-8")
    return out_yaml


def prepare_twin_training_artifacts(
    twin_dir: Path,
    run_musetalk_bake: bool = False,
    musetalk_repo: Path = Path("third_party/MuseTalk"),
) -> dict[str, object]:
    """Build voice slices, MuseTalk YAML, and update twin_manifest.json readiness metadata."""
    manifest_path = twin_dir / "twin_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"twin_manifest.json not found in {twin_dir}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    twin_id = twin_dir.name
    files = manifest.get("files", {})
    voice_wav = Path(files["voice_wav"])
    speak_video = Path(files["speak_video"])

    segments = slice_voice_segments(voice_wav, twin_dir / "voice_segments")
    musetalk_yaml = generate_musetalk_realtime_yaml(
        twin_id=twin_id,
        speak_video=speak_video,
        out_yaml=twin_dir / "musetalk_realtime.yaml",
        preparation=True,
    )

    ready_engines = ["loop_preview"]
    if Path(files["portrait"]).exists():
        ready_engines.append("flashhead")

    if run_musetalk_bake:
        if not musetalk_repo.exists():
            raise FileNotFoundError(f"MuseTalk repo missing at {musetalk_repo}")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.realtime_inference",
                "--inference_config",
                str(musetalk_yaml.resolve()),
                "--result_dir",
                str((twin_dir / "musetalk_cache").resolve()),
                "--unet_model_path",
                "models/musetalkV15/unet.pth",
                "--unet_config",
                "models/musetalkV15/musetalk.json",
                "--version",
                "v15",
                "--fps",
                str(manifest.get("fps", 25)),
            ],
            cwd=musetalk_repo,
            check=True,
        )
        generate_musetalk_realtime_yaml(
            twin_id=twin_id,
            speak_video=speak_video,
            out_yaml=musetalk_yaml,
            preparation=False,
        )
        ready_engines.append("musetalk")

    manifest["voice_segment_count"] = len(segments)
    manifest["musetalk_config"] = str(musetalk_yaml)
    manifest["ready_engines"] = ready_engines
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare Twin voice slices and avatar baking config.")
    parser.add_argument("--twin-dir", type=Path, default=Path("twins/default"))
    parser.add_argument("--run-musetalk", action="store_true", help="Execute MuseTalk 1.5 baking on GPU")
    args = parser.parse_args()
    res = prepare_twin_training_artifacts(args.twin_dir, run_musetalk_bake=args.run_musetalk)
    print(json.dumps({"ready_engines": res["ready_engines"], "voice_segments": res["voice_segment_count"]}, indent=2))


if __name__ == "__main__":
    main()
