#!/usr/bin/env bash
set -euo pipefail

# One-command local demo launcher for Live AI Human (Control API, TTS, Avatar Worker, Agent, Web).
# Requires LiveKit + Qdrant running (docker compose -f infra/docker-compose.yml up -d).

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "Created .env from .env.example (fill DEEPGRAM_API_KEY / GOOGLE_API_KEY for live speech)."
fi

set -a
# shellcheck disable=SC1091
source .env
set +a

uv run python scripts/create_demo_twin.py

PIDS=()
cleanup() {
  echo "Stopping Live AI Human processes..."
  for pid in "${PIDS[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

if [ "$(uname -s)" = "Darwin" ] && [ -z "${TTS_MOCK:-}" ]; then
  TTS_ENGINE="macos_say"
  TTS_MOCK="false"
else
  TTS_ENGINE="${TTS_ENGINE:-chatterbox}"
  TTS_MOCK="${TTS_MOCK:-true}"
fi
TTS_ENGINE="$TTS_ENGINE" TTS_MOCK="$TTS_MOCK" uv run python services/tts_server/app.py --port 8001 &
PIDS+=($!)

uv run python -m services.control_api.app --port 8004 &
PIDS+=($!)

uv run python -m services.avatar_worker.worker --port 8002 &
PIDS+=($!)

uv run python -m agent.main dev &
PIDS+=($!)

(cd web && npm run dev) &
PIDS+=($!)

echo "============================================================"
echo "Live AI Human Demo Running:"
echo "  Web UI      : http://localhost:5173"
echo "  Control API : http://localhost:8004/api/health"
echo "  Passcode    : Set/copy CONTROL_API_TOKEN from .env into the Web UI Passcode field."
echo "============================================================"
wait
