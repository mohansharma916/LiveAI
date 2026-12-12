"""Integration tests for 2-minute Digital Twin preprocessing using real ffmpeg/ffprobe."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from scripts.prepare_twin_assets import prepare_twin_assets, probe_video


def test_prepare_twin_assets_end_to_end(tmp_path: Path) -> None:
    raw_video = tmp_path / "raw_sample.mp4"
    # Generate a 6-second synthetic video with sine audio via ffmpeg
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x480:rate=30:duration=6",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=6",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(raw_video),
        ],
        check=True,
        capture_output=True,
    )

    out_dir = tmp_path / "twin_out"
    manifest = prepare_twin_assets(
        input_video=raw_video,
        output_dir=out_dir,
        subject_name="TestTwin",
        consent_end=1.5,
        speech_end=4.0,
        fps=25,
        width=360,
        height=360,
    )

    assert manifest.subject_name == "TestTwin"
    assert len(manifest.source_video_sha256) == 64
    assert (out_dir / "twin_manifest.json").exists()

    saved = json.loads((out_dir / "twin_manifest.json").read_text(encoding="utf-8"))
    assert saved["fps"] == 25

    for key, file_path in manifest.files.items():
        path = Path(file_path)
        assert path.exists(), f"Missing output for {key}"
        assert path.stat().st_size > 0, f"Empty output for {key}"

    speak_dur, speak_audio = probe_video(Path(manifest.files["speak_video"]))
    assert 2.0 <= speak_dur <= 3.0
    assert speak_audio is False

    listen_dur, listen_audio = probe_video(Path(manifest.files["listen_loop"]))
    assert 1.5 <= listen_dur <= 2.5
    assert listen_audio is False

    voice_dur, voice_audio = probe_video(Path(manifest.files["voice_wav"]))
    assert voice_audio is True
    assert 3.5 <= voice_dur <= 4.5
