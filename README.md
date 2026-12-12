# Live AI Human — Prototype / Single-GPU Scaffold

Self-hosted + Hybrid **Live AI Human** conversational avatar stack supporting **direct 1:1 WebRTC calls** in your own web/mobile app and **Google Meet / Zoom / Teams** participation via Attendee (MIT) or Recall.ai.

- Full architecture, license audit, 25+ research-paper deep-dive, and 6-week roadmap: [reports/Live_AI_Human_Architecture_Research_and_Roadmap.md](reports/Live_AI_Human_Architecture_Research_and_Roadmap.md)
- Complete step-by-step setup, accounts, `.env`, recording script, Linux GPU, and Meet bot playbook: [reports/Live_AI_Human_Complete_Setup_and_Deployment_Guide.md](reports/Live_AI_Human_Complete_Setup_and_Deployment_Guide.md)

## Quickstart

### 1. Start Core Infrastructure (LiveKit + Qdrant)
```bash
cp .env.example .env
# Edit .env: set strong secrets for CONTROL_API_TOKEN and ATTENDEE_WEBHOOK_SECRET
docker compose -f infra/docker-compose.yml up -d
# On a Linux GPU cloud box, add the host-networking override:
# docker compose -f infra/docker-compose.yml -f infra/docker-compose.gpu-prod.yml up -d
```

### 2. One-Command Demo Launch (Local / Solo Prototype)
```bash
uv sync --extra dev
./scripts/run_demo.sh
```
Open `http://localhost:5173`, paste your `CONTROL_API_TOKEN` into **Workspace Access Key**, and click **Quick Join Call** (auto-allocates a unique room + server identity and dispatches `liveai-human-twin`) or paste a Google Meet / Zoom link.

### 3. Replace Demo Twin With a Real 1–2 Minute Consent Recording
```bash
uv run python scripts/prepare_twin_assets.py \
  --input-video path/to/raw_2min_twin.mp4 \
  --output-dir twins/default \
  --subject-name Alex

# Slice voice segments & prepare MuseTalk 1.5 / SoulX-FlashHead metadata
uv run python scripts/train_twin.py --twin-dir twins/default
```

### 4. Individual Services, Full Docker Stack & 100% Open-Source Mode
- **Full Production Docker Stack (Linux CUDA):** `docker compose -f infra/docker-compose.yml -f infra/docker-compose.app.yml up --build -d`
- **Hybrid Mode:** Default in `.env.example` (`Deepgram Flux` + `Gemini 2.5 Flash` + local `Chatterbox-Turbo`/`MuseTalk`/`SoulX-FlashHead`).
- **100% Open-Source Zero-API Mode:** Set `STT_PROVIDER=openai_compatible` (`STT_BASE_URL` pointing to WhisperLiveKit/Kyutai STT), `LLM_PROVIDER=openai_compatible` (`LLM_BASE_URL` pointing to `vLLM` serving `Qwen3-8B` / `Llama-3.3-8B`), and `TTS_ENGINE=cosyvoice` or `chatterbox`.
- **Google Meet / Zoom Bot:** See [infra/attendee-setup.md](infra/attendee-setup.md) and run `uv run uvicorn integrations.attendee_webhook:app --port 8003`.

### 5. Linux GPU Production Models, Conversation Eval & Latency Probe
```bash
# Download SoulX-FlashHead Model_Lite (Apache 2.0) / MuseTalk 1.5 (MIT) + Chatterbox-Turbo TTS
./scripts/setup_gpu_models.sh flashhead
./scripts/setup_gpu_models.sh tts

# Measure TTS-to-Avatar-Frame & Barge-In Flush latency + run turn-gating eval
uv run python scripts/benchmark_latency.py --trials 5
uv run python scripts/eval_conversation.py
```

## Run Tests
```bash
uv run pytest
```
