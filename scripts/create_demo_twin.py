#!/usr/bin/env python3
"""Create a synthetic demo twin under ./twins/default for immediate zero-camera local runs."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.prepare_twin_assets import prepare_twin_assets


def create_demo_twin(output_dir: Path = Path("twins/default")) -> None:
    """Generate a synthetic 8-second test video and process it into twins/default assets."""
    if (output_dir / "twin_manifest.json").exists():
        print(f"Demo twin already exists at {output_dir}")
        return

    with tempfile.TemporaryDirectory() as tmp:
        raw_path = Path(tmp) / "synthetic_raw.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=720x720:rate=30:duration=8",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=220:sample_rate=48000:duration=8",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(raw_path),
            ],
            check=True,
            capture_output=True,
        )
        prepare_twin_assets(
            input_video=raw_path,
            output_dir=output_dir,
            subject_name="Alex (Demo)",
            consent_end=1.5,
            speech_end=5.0,
            fps=25,
            width=720,
            height=720,
        )
        print(f"Created demo twin assets under {output_dir}")


if __name__ == "__main__":
    create_demo_twin()
