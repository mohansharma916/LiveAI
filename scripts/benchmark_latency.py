#!/usr/bin/env python3
"""Synthetic loopback micro-benchmark: Mock-TTS HTTP stream -> SyncedAVBuffer + LoopPreviewRenderer.

IMPORTANT: This does NOT measure real production latency (it uses TTS_MOCK=true, CPU
loop frames, and no WebSocket / LiveKit SFU / STT EOT / LLM TTFT / FlashHead GPU step).
Use an end-to-end browser-to-LiveKit probe for real ear-to-ear latency numbers.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from pathlib import Path

import httpx
import uvicorn

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from services.avatar_worker.engines import LoopPreviewRenderer
from services.avatar_worker.worker import SyncedAVBuffer
from services.tts_server.app import app as tts_app


async def _run_benchmark(trials: int) -> dict[str, object]:
    """Run local loopback micro-benchmark against mock TTS and in-process SyncedAVBuffer."""
    os.environ.setdefault("TTS_MOCK", "true")
    config = uvicorn.Config(tts_app, host="127.0.0.1", port=18001, log_level="error")
    server = uvicorn.Server(config)
    srv_task = asyncio.create_task(server.serve())

    async with httpx.AsyncClient() as client:
        for _ in range(30):
            try:
                r = await client.get("http://127.0.0.1:18001/health")
                if r.status_code == 200:
                    break
            except httpx.HTTPError:
                await asyncio.sleep(0.05)

        renderer = LoopPreviewRenderer(
            listen_video=Path("./twins/default/twin_listen_loop.mp4"),
            speak_video=Path("./twins/default/twin_speak_25fps.mp4"),
            width=360,
            height=360,
            fps=25,
        )
        av_buf = SyncedAVBuffer(sample_rate=24000, fps=25, on_clear=renderer.reset)

        mock_tts_ttfa_ms: list[float] = []
        buffer_first_frame_ms: list[float] = []
        local_clear_ms: list[float] = []

        for idx in range(trials):
            prompt = f"Trial {idx + 1}: Check HTTP chunking and local A/V buffer path."
            t0 = time.perf_counter()
            first_audio_ts: float | None = None

            async with client.stream(
                "POST",
                "http://127.0.0.1:18001/v1/tts/stream",
                json={"text": prompt, "sample_rate": 24000},
                timeout=20.0,
            ) as resp:
                resp.raise_for_status()
                async for chunk in resp.aiter_bytes(chunk_size=1920):
                    if not chunk:
                        continue
                    if first_audio_ts is None:
                        first_audio_ts = time.perf_counter()
                        mock_tts_ttfa_ms.append((first_audio_ts - t0) * 1000.0)
                    await av_buf.push_pcm(chunk)
                    pcm_slice, speaking = await av_buf.pop_video_slice()
                    if speaking:
                        _ = renderer.step(pcm_slice, 24000, speaking=True)
                        if len(buffer_first_frame_ms) == idx:
                            buffer_first_frame_ms.append((time.perf_counter() - t0) * 1000.0)
                        break

            t_clear = time.perf_counter()
            await av_buf.clear()
            _, speaking_after = await av_buf.pop_video_slice()
            assert speaking_after is False
            local_clear_ms.append((time.perf_counter() - t_clear) * 1000.0)

    server.should_exit = True
    await srv_task

    return {
        "benchmark_scope": "synthetic_loopback_microbenchmark_only",
        "trials": trials,
        "synthetic_mock_tts_ttfa_median_ms": round(statistics.median(mock_tts_ttfa_ms), 2),
        "synthetic_buffer_first_frame_median_ms": round(statistics.median(buffer_first_frame_ms), 2),
        "local_bytearray_clear_median_ms": round(statistics.median(local_clear_ms), 3),
        "warning": (
            "Excludes Deepgram Flux EOT, LLM TTFT, Chatterbox/GPU TTS inference, "
            "FlashHead/MuseTalk inference, WebSocket IPC, and LiveKit WebRTC network RTT."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Synthetic loopback micro-benchmark (Mock TTS + SyncedAVBuffer only)."
    )
    parser.add_argument("--trials", type=int, default=5)
    args = parser.parse_args()
    report = asyncio.run(_run_benchmark(args.trials))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
