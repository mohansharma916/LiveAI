# Live AI Human — Complete Setup, Configuration & Deployment Guide

This guide covers **every account, hardware specification, port, environment variable, recording step, GPU model download, Google Meet/Zoom bot setup, TLS configuration, and verification test** required to run your **Live AI Human** system locally on macOS (for rapid voice/workflow testing) and in production on a Linux CUDA GPU server (`1× RTX 4090` Hybrid or `1× L40S` 100% Open-Source).

**Related Workspace Documents:**
- Architecture, 25+ Paper Study & 6-Week Roadmap: [Live_AI_Human_Architecture_Research_and_Roadmap.md](file:///Users/user/Documents/Projects/LIVEAI/reports/Live_AI_Human_Architecture_Research_and_Roadmap.md)
- Repository Quickstart: [README.md](file:///Users/user/Documents/Projects/LIVEAI/README.md)
- Attendee Meet Bot Notes: [attendee-setup.md](file:///Users/user/Documents/Projects/LIVEAI/infra/attendee-setup.md)

---

## 1. Complete Requirements Checklist (What You Need Before Starting)

### 1.1 Hardware Tiers (Choose Your Deployment Mode)

| Mode | Machine / GPU | What Runs Where | Concurrency | Estimated Cost |
|---|---|---|---|---|
| **Mode 1: Local Dev & Voice/Flow Testing (macOS/CPU)** | Existing Mac (Apple Silicon / Intel, 16 GB+ RAM) | `LiveKit` + `Coturn` + `Qdrant` (Docker), `Control API`, `Agent`, `TTS_MOCK=true`, `LoopPreviewRenderer` (real MP4 video loop), `Web UI` | 1 test call | Cloud APIs only (`~$0.008/min`) |
| **Mode 2: Hybrid Production (Recommended)** | **1× NVIDIA RTX 4090 (24 GB VRAM)** + 8–16 vCPU + 32–64 GB RAM, Ubuntu 22.04/24.04 | GPU runs `SoulX-FlashHead Model_Lite` (or `MuseTalk 1.5`) + `Chatterbox-Turbo` TTS + `SenseVoiceSmall`; CPU runs `LiveKit` + `Agent` + `Mem0/Qdrant` + `Control API`; Cloud APIs handle `Deepgram Flux` STT + `Gemini 2.5 Flash` | **1–3 concurrent live calls** | GPU `~$0.34–$0.39/hr` (RunPod Community) or `~$0.89/hr` (Secure) + `~$0.015–$0.018/min` |
| **Mode 3: 100% Open-Source Zero-API** | **1× NVIDIA L40S (48 GB VRAM)** + 16 vCPU + 64 GB RAM, Ubuntu 22.04/24.04 | Everything self-hosted on 1 GPU: `vLLM` (`Qwen3-8B` / `Llama-3.3-8B`), `Kyutai STT` / `WhisperLiveKit`, `CosyVoice 2/3` (or `Chatterbox-Turbo`), `SoulX-FlashHead Model_Lite`, `SenseVoiceSmall`, plus CPU `LiveKit` + `Attendee` | **1–3 concurrent live calls** | GPU `~$0.44–$0.79/hr` (RunPod Community) (`~$0.005–$0.014/min`, `$0` AI APIs) |
| **Meeting Bot Node (CPU, Optional if using Recall.ai)** | Dedicated `4–8 vCPU`, `8–16 GB RAM` Linux VM (or co-hosted if CPU allows) | Self-hosted `attendee-labs/attendee` running headful Chrome (`Xvfb`) per Google Meet / Zoom / Teams room | ~1–2 Chrome bots per 4 vCPU (`--in-process-gpu`) | `~$20–$40/mo` VPS (or Recall.ai `$0.50/hr` PAYG / `$0.25/hr` startup) |

### 1.2 Accounts & External Services You Must Set Up

| Service | Needed For Mode | Purpose | Where / Notes |
|---|---|---|---|
| **Deepgram Account + API Key** | Mode 1, Mode 2 | `flux-general-en` streaming English STT + built-in turn detection (`$0.0065/min` PAYG; `$200` free trial credit typically offered) | Sign up at Deepgram Console → create API Key → set `DEEPGRAM_API_KEY` |
| **Google AI Studio (Gemini) API Key** | Mode 1, Mode 2 | `gemini-3.5-flash-lite` fast conversational brain + `Mem0` extraction/embeddings | Google AI Studio → create API Key → set `GOOGLE_API_KEY` |
| **Cloud GPU Provider Account** (e.g., RunPod, Lambda, AWS) | Mode 2, Mode 3 | Rent Ubuntu Linux instance with RTX 4090 (24 GB) or L40S (48 GB) and public IP + open UDP ports | Verify provider allows **custom inbound UDP ranges** (RunPod/AWS EC2/bare-metal VPS allow this; serverless HTTP-only containers do NOT work for WebRTC UDP!) |
| **Hugging Face Account + Token** | Mode 2, Mode 3 | Download `Soul-AILab/SoulX-FlashHead-1_3B`, `facebook/wav2vec2-base-960h`, `Chatterbox-Turbo`, `FunAudioLLM/SenseVoiceSmall` | `huggingface-cli login` or `HF_TOKEN` env var |
| **Domain Name + DNS** | Mode 2, Mode 3 (and Google Meet) | HTTPS + WSS TLS (`app.yourdomain.com`, `livekit.yourdomain.com`, `api.yourdomain.com`). **Mandatory** because browsers block webcam/mic `getUserMedia` over plain `http://` on non-localhost domains, and Attendee/Recall block `localhost`! | Cloudflare / Namecheap / Route53 pointing A records to your server public IP |
| **Google Workspace Bot Account** *(Optional for Meet)* | Google Meet Lobby Bypass | Dedicated Workspace account (e.g. `alex-ai@yourdomain.com`) with SAML SSO configured for `Attendee` so the Twin skips the Google Meet waiting room | See **Section 7.2** |
| **Recall.ai API Key** *(Optional fallback)* | Managed Meet/Zoom Fallback | Zero-ops alternative to self-hosting `Attendee` (`$0.50/hr` PAYG; `$0.25/hr` startup) | Set `MEETING_BOT_PROVIDER=recall` and `RECALL_API_KEY` |

### 1.3 Software Prerequisites

- **Local macOS:** Docker Desktop, Homebrew, `python 3.11+`, `uv`, `ffmpeg` (with `ffprobe`), `git`, `node 20+` (`npm`).
- **Linux GPU Server (Ubuntu 22.04/24.04):**
  - NVIDIA Driver (`550+` / CUDA `12.4+`) + **NVIDIA Container Toolkit** (`nvidia-ctk`) if running via Docker Compose.
  - System packages: `ffmpeg`, `git`, `git-lfs`, `pulseaudio`, `xvfb`, `libsndfile1`, `curl`, `uv`, `docker` + `docker compose` plugin, and `caddy` (for automatic HTTPS/WSS certificates).

---

## 2. Port & Firewall Matrix (Must Be Open on Cloud Server)

Configure your cloud firewall (RunPod public port mappings, AWS Security Group, or `ufw`) before starting WebRTC calls:

| Port(s) | Protocol | Service | Who Connects |
|---|---|---|---|
| `80`, `443` | TCP | Caddy TLS Proxy | Users (`https://app...`), Meet Bot (`?bot=1`), LiveKit `wss://` |
| `7880` | TCP | LiveKit Signaling (HTTP/WS) | Caddy proxy / internal Docker (`ws://`) |
| `7881` | TCP | LiveKit WebRTC-over-TCP fallback | Clients behind strict UDP-blocking firewalls |
| `50000–50050` *(dev)* / `50000–60000` *(prod)* | **UDP** | LiveKit WebRTC Media (Opus + VP8/H.264) | Direct client browser / mobile / Meet bot WebRTC |
| `3478` | UDP & TCP | Coturn STUN/TURN listener | WebRTC ICE relay clients |
| `40000–49999` | **UDP** | Coturn TURN relay media range | Relayed WebRTC media packets |
| `8000` | TCP | Attendee Bot API *(internal/private or auth'd)* | `Control API` / `meeting_bot.py` |
| `8001` | TCP | TTS Server (`Chatterbox` / `CosyVoice`) | `Agent` (`127.0.0.1` or internal Docker network) |
| `8002` | TCP | Multi-Room Avatar Worker (HTTP + WS) | `Agent` (`127.0.0.1` or internal Docker network) |
| `8003` | TCP | Attendee Webhook (`/webhooks/attendee`) | Self-hosted `Attendee` container (via Caddy HTTPS if remote) |
| `8004` | TCP | Control API (`/api/token`, `/api/twins`, `/api/meetings/join`) | Proxied via Nginx/Caddy at `/api/` |
| `6333` | TCP | Qdrant Vector DB (`Mem0`) | `Agent` & `Control API` (keep **private/localhost only**) |

---

## 3. Environment Configuration (`.env` Reference & Modes)

Copy the template and generate cryptographically strong secrets:

```bash
cd /Users/user/Documents/Projects/LIVEAI
cp .env.example .env

# Generate strong secrets for LIVEKIT_API_SECRET, CONTROL_API_TOKEN, and ATTENDEE_WEBHOOK_SECRET:
python3 -c 'import secrets; print("LIVEKIT_API_SECRET=" + secrets.token_urlsafe(32)); print("CONTROL_API_TOKEN=" + secrets.token_urlsafe(24)); print("ATTENDEE_WEBHOOK_SECRET=" + secrets.token_urlsafe(24))'
```

### 3.1 Variable-by-Variable Reference

| Variable | Description | Dev Value (macOS) | Hybrid Prod (RTX 4090) | 100% OSS Prod (L40S) |
|---|---|---|---|---|
| `LIVEKIT_URL` | Internal WebSocket URL used by `Agent` and `AvatarWorker` | `ws://localhost:7880` | `ws://127.0.0.1:7880` (or `ws://livekit:7880` in Docker) | `ws://127.0.0.1:7880` |
| `LIVEKIT_PUBLIC_URL` | Public WebSocket URL sent to browsers & mobile SDKs | `ws://localhost:7880` | `wss://livekit.yourdomain.com` | `wss://livekit.yourdomain.com` |
| `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` | Must match `keys:` inside [livekit.yaml](file:///Users/user/Documents/Projects/LIVEAI/infra/livekit.yaml) | `devkey` / template secret | Generate unique key + 32+ char secret | Generate unique key + 32+ char secret |
| `LIVEKIT_AGENT_NAME` | Explicit LiveKit dispatch agent name (`RoomAgentDispatch`) | `liveai-human-twin` | `liveai-human-twin` | `liveai-human-twin` |
| `CONTROL_API_TOKEN` / `CORS_ALLOW_ORIGINS` | Control API auth token + explicit allowed origins | Dev token / `http://localhost:5173` | Strong random secret / `https://app.yourdomain.com` | Strong random secret / `https://app.yourdomain.com` |
| `REQUIRE_CONSENT_VERIFICATION` | Enforce STT transcription check on uploaded consent video | `true` (or `false` offline mock only) | `true` | `true` |
| `DEEPGRAM_API_KEY` | Deepgram Flux STT key | Your key | Your key | *(leave empty)* |
| `STT_PROVIDER` / `STT_MODEL` / `STT_BASE_URL` | STT engine routing | `deepgram` / `flux-general-en` | `deepgram` / `flux-general-en` | `openai_compatible` / `whisper-1` / `http://127.0.0.1:8081/v1` |
| `GOOGLE_API_KEY` | Gemini API key (`gemini-3.5-flash-lite` + Mem0) | Your key | Your key | *(optional if local Mem0/vLLM)* |
| `LLM_PROVIDER` / `LLM_MODEL` / `LLM_BASE_URL` | LLM engine routing | `google` / `gemini-3.5-flash-lite` | `google` / `gemini-3.5-flash-lite` | `openai_compatible` / `Qwen/Qwen3-8B` / `http://127.0.0.1:8080/v1` |
| `OPENAI_API_KEY` | OpenAI key or dummy key for local `vLLM` | *(empty)* | *(optional)* | `local-oss-key` |
| `TTS_ENGINE` / `TTS_MOCK` | `chatterbox` \| `cosyvoice` \| `macos_say` \| `mock` | `macos_say` (`TTS_MOCK=false`) | `chatterbox` (`TTS_MOCK=false`) | `cosyvoice` or `chatterbox` (`TTS_MOCK=false`) |
| `TTS_SERVER_URL` | TTS microservice URL | `http://127.0.0.1:8001` | `http://127.0.0.1:8001` | `http://127.0.0.1:8001` |
| `AVATAR_ENGINE` | `loop_preview` \| `flashhead` \| `musetalk` | `loop_preview` | `flashhead` (or `musetalk`) | `flashhead` (or `musetalk`) |
| `AVATAR_WORKER_URL` / `AVATAR_MAX_SESSIONS` | Multi-room GPU avatar worker & concurrency cap | `http://127.0.0.1:8002` / `3` | `http://127.0.0.1:8002` / `3` | `http://127.0.0.1:8002` / `3` |
| `MEM0_ENABLED` / `QDRANT_HOST` / `MEM0_RECALL_TIMEOUT_MS` | Non-blocking pre-turn recall | `true` / `127.0.0.1` / `350` | `true` / `127.0.0.1` / `350` | `true` / `127.0.0.1` / `350` |
| `EMOTION_PERCEPTION_ENABLED` / `AI_DISCLOSURE_ON_JOIN` | Compliance toggles (set `EMOTION_PERCEPTION_ENABLED=false` for EU workplaces!) | `true` / `true` | `true` / `true` | `true` / `true` |
| `MEETING_BOT_PROVIDER` / `ATTENDEE_*` / `RECALL_*` | Meeting bot selection (`attendee` or `recall`) | `attendee` | `attendee` (or `recall`) | `attendee` |
| `WEB_APP_PUBLIC_URL` | Public HTTPS URL of your `web` frontend (used for `?bot=1`) | ngrok HTTPS URL | `https://app.yourdomain.com` | `https://app.yourdomain.com` |

---

## 4. Part A — Local macOS Development Setup (Step-by-Step)

Use this mode to verify voice calls, turn-taking, MediaPipe cues, Twin Studio onboarding, and Mem0 memory right on your Mac before renting a GPU.

### Step A1: Install System Dependencies
```bash
# Verify required tools (install any missing ones via Homebrew)
brew install ffmpeg uv node
# Ensure Docker Desktop is installed and running:
open -a Docker
docker info
```

### Step A2: Install Python & Web Dependencies
```bash
cd /Users/user/Documents/Projects/LIVEAI
uv sync --extra dev
(cd web && npm install)
```

### Step A3: Start Core Infrastructure (`LiveKit`, `Qdrant`)
```bash
cd /Users/user/Documents/Projects/LIVEAI
docker compose -f infra/docker-compose.yml up -d
docker compose -f infra/docker-compose.yml ps
```
Confirm both containers (`liveai-livekit`, `liveai-qdrant`) show `Up`.

### Step A4: Configure `.env` & Launch the Demo Stack
1. Edit `.env` and set `DEEPGRAM_API_KEY=...`, `GOOGLE_API_KEY=...`, and keep `AVATAR_ENGINE=loop_preview`.
2. Start everything in one command with [run_demo.sh](file:///Users/user/Documents/Projects/LIVEAI/scripts/run_demo.sh):
   ```bash
   TTS_MOCK=true ./scripts/run_demo.sh
   ```
   *(If you want real voice cloning on Mac Apple Silicon/CPU without waiting for mock mode, wait — `ChatterboxTurboTTS` falls back to mock when CUDA is absent; to hear real voice during Mac-only dev without a CUDA GPU, either set `TTS_MOCK=false` on a CUDA box or pair `agent/main.py` temporarily with an API TTS plugin.)*
3. Check health in another terminal:
   ```bash
   curl -s http://127.0.0.1:8004/api/health | python3 -m json.tool
   ```
   Verify `"tts_server": "ok"`, `"avatar_worker": "ok"`, `"qdrant": "ok"`, and `"livekit": "ok"`.
4. Open `http://localhost:5173` in Chrome, enter your name, toggle **Share facial cues**, and click **Quick Join Call**.

---

## 5. Part B — Recording, Onboarding & Training Your Real 2-Minute Digital Twin

For top photorealism and likeness (`Fine-tuned Digital Twins from 1–2 min consent video + voice recording`), follow this exact capture protocol.

### 5.1 Studio Capture Checklist
- **Resolution & Frame Rate:** `1080p` (`1920×1080` or `1280×720`) at constant `25 fps` or `30 fps`.
- **Framing:** Head and upper shoulders centered, eye-level lens, looking straight into the camera; keep `20%` headroom above the hair. Never move the chair or cover the mouth with hands.
- **Lighting & Background:** Soft front-facing key light (window or ring light), no harsh backlighting, stationary uncluttered background.
- **Audio:** Quiet room (`<35 dBA` noise floor), lapel/condenser mic ~15–20 cm from mouth, zero echo or fan noise.

### 5.2 Exact 2-Minute Performance Script
Record one continuous `120-second` video:
1. **`0:00 – 0:15` (Spoken Biometric Consent — Mandatory):**
   > *"I, [Full Name], consent to the creation and real-time conversational use of a digital twin replica of my voice and likeness."*
2. **`0:15 – 1:15` (Expressive Speech — 4 Emotional Registers, ~15s each):**
   - *Warm/Welcoming:* "Hey! It's great to finally meet face to face. Thanks for jumping on—how has your week been going so far?"
   - *Focused/Analytical:* "Let's walk through the numbers carefully. First we need to confirm the Tuesday timeline, then verify the deployment budget."
   - *Curious/Surprised:* "Oh, really? Wait—tell me more about how your team pulled that off in just two weeks!"
   - *Empathetic/Calm:* "I completely understand why that felt frustrating. Take your time, and we will figure out the cleanest fix together."
3. **`1:15 – 2:00` (Silent Attentive Listening — Critical!):**
   - Stop speaking completely. Keep your lips gently closed in a relaxed neutral/warm expression for `45 seconds`, blinking naturally every 3–5 seconds and giving 3–4 subtle attentive micro-nods. *(This prevents robotic frozen staring while the human user speaks!)*

### 5.3 Process & Bake the Twin Assets

**Option 1 — In-Browser (Twin Studio Modal):**
- Open `http://localhost:5173` → click **+ Create / Record Twin** → either record directly using the built-in 3-phase teleprompter or upload your `.mp4`/`.mov` file → click **Build Digital Twin Assets**.

**Option 2 — CLI Preprocessing & Voice/Avatar Preparation:**
```bash
# 1. Split raw video into consent archive, 25fps speak video, 25fps listen loop, portrait PNG & 24kHz WAV
uv run python scripts/prepare_twin_assets.py \
  --input-video ~/Downloads/my_2min_twin.mp4 \
  --output-dir twins/maya \
  --subject-name "Maya" \
  --consent-end 15.0 \
  --speech-end 75.0 \
  --fps 25 --width 720 --height 720

# 2. Slice 24kHz WAV into 5s segments & generate MuseTalk 1.5 / SoulX-FlashHead metadata
uv run python scripts/train_twin.py --twin-dir twins/maya
```

**Option 3 — Bake MuseTalk 1.5 Identity Materials (On Linux CUDA GPU):**
```bash
# After running ./scripts/setup_gpu_models.sh musetalk and downloading MuseTalk weights:
uv run python scripts/train_twin.py --twin-dir twins/maya --run-musetalk
```
*(Optional 1-minute fine-tuned voice upgrade: if you want higher vocal cloning similarity than Chatterbox/CosyVoice zero-shot, feed `twins/maya/voice_segments/*.wav` into `RVC-Boss/GPT-SoVITS` [MIT] for a ~5-minute fine-tune and expose its streaming endpoint on port `8001`.)*

---

## 6. Part C — Linux CUDA GPU Server Production Setup (Hybrid Mode — 1× RTX 4090)

### Step C1: Provision the Linux GPU Host
Provision an **Ubuntu 22.04 or 24.04** cloud VM with:
- **GPU:** `1× NVIDIA RTX 4090 (24 GB VRAM)` (Hybrid) or `1× NVIDIA L40S (48 GB VRAM)` (All-Open-Source)
- **Disk:** `100+ GB NVMe SSD` (weights + Docker images require `~40–60 GB`)
- **Public IP & Open Firewall Ports:** Open every port in **Section 2** (`80, 443, 7880, 7881, 3478, 50000-60000/udp, 40000-49999/udp`).

Install base tools on the VM:
```bash
sudo apt-get update && sudo apt-get install -y \
  ffmpeg git git-lfs pulseaudio xvfb libsndfile1 curl ca-certificates debian-keyring debian-archive-keyring apt-transport-https

# Verify NVIDIA driver & CUDA visibility:
nvidia-smi

# Install uv:
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.local/bin/env

# Install Caddy (automatic Let's Encrypt HTTPS + WSS):
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt-get update && sudo apt-get install -y caddy
```
*(Ensure Docker + NVIDIA Container Toolkit are installed if launching via Docker Compose: `sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker`.)*

### Step C2: Clone Repo & Download Open-Source GPU Weights
```bash
git clone <your-repo-url> liveai && cd liveai
cp .env.example .env

# Install main Python env + build web bundle:
uv sync --no-dev
(cd web && npm ci && npm run build)

# Authenticate Hugging Face (for SoulX-FlashHead / Chatterbox weights):
uv run huggingface-cli login

# Download SoulX-FlashHead Model_Lite (Apache 2.0, up to 96 FPS / 3 streams on 4090) + isolated Chatterbox-Turbo TTS:
./scripts/setup_gpu_models.sh flashhead
./scripts/setup_gpu_models.sh tts
```
*(If using **MuseTalk 1.5** instead of **SoulX-FlashHead**, also run `./scripts/setup_gpu_models.sh musetalk && cd third_party/MuseTalk && bash download_weights.sh && cd ../..`.)*

### Step C3: Update Production `livekit.prod.yaml` & `.env`
1. Edit [livekit.prod.yaml](file:///Users/user/Documents/Projects/LIVEAI/infra/livekit.prod.yaml) (mounted automatically when launching with [docker-compose.gpu-prod.yml](file:///Users/user/Documents/Projects/LIVEAI/infra/docker-compose.gpu-prod.yml)) with `use_external_ip: true`, widened UDP range, optional LiveKit built-in `turn:`, and strong API secret:
   ```yaml
   port: 7880
   rtc:
     tcp_port: 7881
     port_range_start: 50000
     port_range_end: 60000
     use_external_ip: true
   keys:
     prodkey: "<YOUR_GENERATED_32_PLUS_CHAR_SECRET>"
   # Optional built-in LiveKit TURN for strict corporate NATs (requires TLS domain):
   # turn:
   #   enabled: true
   #   domain: turn.yourdomain.com
   #   udp_port: 3478
   #   tls_port: 5349
   ```
2. Edit `.env` with matching `LIVEKIT_API_KEY=prodkey`, `LIVEKIT_API_SECRET=...`, `CONTROL_API_TOKEN=...`, `ATTENDEE_WEBHOOK_SECRET=...`, `CORS_ALLOW_ORIGINS=https://app.yourdomain.com`, `LIVEKIT_PUBLIC_URL=wss://livekit.yourdomain.com`, `WEB_APP_PUBLIC_URL=https://app.yourdomain.com`, `AVATAR_ENGINE=flashhead` (or `musetalk`), `TTS_ENGINE=chatterbox`, `TTS_MOCK=false`, `AVATAR_MAX_SESSIONS=3`, plus `DEEPGRAM_API_KEY` and `GOOGLE_API_KEY`.

### Step C4: Configure TLS Reverse Proxy (`/etc/caddy/Caddyfile`)
Point DNS A records (`app.yourdomain.com`, `livekit.yourdomain.com`, `webhook.yourdomain.com`) to `<YOUR_SERVER_PUBLIC_IP>`, then write `/etc/caddy/Caddyfile`:

```caddy
app.yourdomain.com {
    reverse_proxy 127.0.0.1:5173
}

livekit.yourdomain.com {
    reverse_proxy 127.0.0.1:7880
}

webhook.yourdomain.com {
    reverse_proxy 127.0.0.1:8003
}
```
Reload Caddy:
```bash
sudo systemctl reload caddy
```

### Step C5: Launch the Production Stack
**Option 1 — Full Docker Compose (with GPU + Host Networking):**
```bash
docker compose \
  -f infra/docker-compose.yml \
  -f infra/docker-compose.gpu-prod.yml \
  -f infra/docker-compose.app.yml \
  up --build -d
```

**Option 2 — Direct Bare-Metal Processes (Fastest Debugging on RunPod Pods without DinD):**
```bash
# 1. Start LiveKit, Coturn & Qdrant:
docker compose -f infra/docker-compose.yml -f infra/docker-compose.gpu-prod.yml up -d

# 2. Start GPU TTS server (isolated venv):
uv --project services/tts_server run python services/tts_server/app.py --host 0.0.0.0 --port 8001 &

# 3. Start Multi-Room GPU Avatar Worker (1 loaded model serving up to 3 rooms):
uv run python -m services.avatar_worker.worker --host 0.0.0.0 --port 8002 &

# 4. Start Control API + Webhook + LiveKit Agent + Static Web UI:
uv run python -m services.control_api.app --host 0.0.0.0 --port 8004 &
uv run uvicorn integrations.attendee_webhook:app --host 0.0.0.0 --port 8003 &
uv run python -m agent.main start &
(cd web && npm run preview -- --host 0.0.0.0 --port 5173) &
```

---

## 7. Part D — 100% Open-Source Zero-API Mode (On 1× L40S 48 GB VRAM)

To eliminate Deepgram and Gemini API bills completely and keep 100% of audio/text processing on your own GPU (`~$0.005–$0.014/min`):

### Step D1: Budget Your 48 GB L40S VRAM
| Resident GPU Workload | Recommended Open-Source Model | Est. VRAM | Port |
|---|---|---:|---|
| **LLM Brain (`vLLM`)** | `Qwen/Qwen3-8B` or `meta-llama/Llama-3.3-8B-Instruct` (AWQ/FP8, `--gpu-memory-utilization 0.25`) | `~8–10 GB` | `8080` |
| **Streaming STT** | `WhisperLiveKit` / `Speaches` (`faster-whisper-large-v3-turbo` or `parakeet-tdt-0.6b`) | `~3–4 GB` | `8081` |
| **Expressive TTS** | `FunAudioLLM/CosyVoice2-0.5B` (Apache 2.0) or `Chatterbox-Turbo` (MIT) | `~4–6 GB` | `8001` |
| **Avatar Renderer (1–3 rooms)** | `SoulX-FlashHead Model_Lite` (Apache 2.0) or `MuseTalk 1.5` (MIT) | `~8–16 GB` | `8002` |
| **Vocal Emotion** | `FunAudioLLM/SenseVoiceSmall` | `~1.5 GB` | *(in-process)* |
| **Total Peak** | **Fits comfortably on `1× L40S (48 GB)`** | **`~25–37 GB`** | — |

### Step D2: Start Open-Source LLM & STT Servers
```bash
# 1. Start vLLM OpenAI-compatible LLM server on port 8080:
uv tool run vllm serve Qwen/Qwen3-8B \
  --host 127.0.0.1 --port 8080 \
  --gpu-memory-utilization 0.25 \
  --max-model-len 4096

# 2. Start OpenAI-compatible Faster-Whisper / Speaches STT server on port 8081:
docker run -d --gpus all -p 8081:8000 ghcr.io/speaches-ai/speaches:latest-cuda
```

### Step D3: Install `CosyVoice` (Optional Apache 2.0 Alternative to Chatterbox) & Switch `.env`
```bash
git clone --depth 1 https://github.com/FunAudioLLM/CosyVoice.git third_party/CosyVoice
# Install CosyVoice inside services/tts_server or dedicated venv per CosyVoice README, then set:
```
Update `.env`:
```env
DEEPGRAM_API_KEY=
STT_PROVIDER=openai_compatible
STT_MODEL=Systran/faster-whisper-large-v3-turbo
STT_BASE_URL=http://127.0.0.1:8081/v1

LLM_PROVIDER=openai_compatible
LLM_MODEL=Qwen/Qwen3-8B
LLM_BASE_URL=http://127.0.0.1:8080/v1
OPENAI_API_KEY=local-oss-key

TTS_ENGINE=cosyvoice
TTS_MOCK=false
AVATAR_ENGINE=flashhead
```

---

## 8. Part E — Google Meet, Zoom & Microsoft Teams Integration

### Option E1: Self-Hosted Attendee (MIT, `$0/min` Software Cost)

1. **Deploy Attendee** (follow [infra/attendee-setup.md](file:///Users/user/Documents/Projects/LIVEAI/infra/attendee-setup.md)):
   ```bash
   git clone https://github.com/attendee-labs/attendee.git
   cd attendee
   docker compose -f dev.docker-compose.yaml build
   docker compose -f dev.docker-compose.yaml run --rm attendee-app-local python init_env.py > .env
   # Edit attendee/.env with DB/Redis/S3 storage settings
   docker compose -f dev.docker-compose.yaml exec attendee-app-local python manage.py migrate
   docker compose -f dev.docker-compose.yaml up -d
   ```
2. Open Attendee (`http://localhost:8000`), generate an API token, and register your webhook endpoint `https://webhook.yourdomain.com/webhooks/attendee` so typing `/stop` in Meet/Zoom chat triggers immediate bot exit via [attendee_webhook.py](file:///Users/user/Documents/Projects/LIVEAI/integrations/attendee_webhook.py).
3. **Configure Signed-In Google Workspace Bot (Required to Bypass the Meet Lobby):**
   - Create a dedicated Workspace user (e.g. `alex-ai@yourdomain.com`) with its profile name & portrait photo set.
   - Follow Attendee's `docs/signed_in_bots.md` guide to wire SAML SSO IdP authentication.
   - When scheduling a Google Meet, add `alex-ai@yourdomain.com` to the Calendar Invite; stay under `30–50` concurrent calls per Google account.
4. Update `.env`:
   ```env
   MEETING_BOT_PROVIDER=attendee
   ATTENDEE_API_URL=http://127.0.0.1:8000
   ATTENDEE_API_TOKEN=<your_attendee_token>
   WEB_APP_PUBLIC_URL=https://app.yourdomain.com
   ```

### Option E2: Recall.ai Managed Bot Fallback (Fastest Setup)
If you do not want to manage Chrome/Xvfb/Workspace SAML bots yet:
1. Sign up at Recall.ai and grab your API key.
2. Update `.env`:
   ```env
   MEETING_BOT_PROVIDER=recall
   RECALL_API_URL=https://us-west-2.recall.ai
   RECALL_API_KEY=<your_recall_api_key>
   WEB_APP_PUBLIC_URL=https://app.yourdomain.com
   ```
3. Dispatch the Twin to any live Google Meet, Zoom, or Teams URL either from the Web UI (**Invite Twin to Meeting**) or CLI (auto-generates a unique room if `--room` is omitted):
   ```bash
   uv run python -m integrations.meeting_bot join-meeting \
     --meeting-url "https://meet.google.com/xxx-yyyy-zzz"
   ```

---

## 9. Part F — Verification, Benchmarking, Compliance & Troubleshooting

### 9.1 Pre-Flight Automated Verification Commands
Run these checks on your target host before inviting live users:

```bash
cd /Users/user/Documents/Projects/LIVEAI

# 1. Lint & full unit/integration test suite
uv run ruff check agent services scripts integrations tests
uv run pytest -v

# 2. Group-call gate, RLHF filler sanitizer & barge-in truncation eval
uv run python scripts/eval_conversation.py

# 3. Synthetic loopback micro-benchmark (Mock TTS -> SyncedAVBuffer only)
uv run python scripts/benchmark_latency.py --trials 5

# 4. Live service health check (while services are running)
curl -s http://127.0.0.1:8004/api/health | python3 -m json.tool
```

### 9.2 Live Ear-to-Ear Acoustic & Backchannel Validation
Because framework logs understate real listener wait by `9–22%` (`arXiv:2611.19118`), measure from a **second physical laptop/phone**:
1. Record a call while asking 10 short questions; measure waveform gap from end of your speech to first frame/word heard -> target **`<1,250 ms` (Own App)**, **`<2,000 ms` (Google Meet)**.
2. Say `"mm-hmm"`, `"yeah"`, `"okay"` mid-sentence 10 times while the Twin speaks -> confirm it **keeps speaking** on `>=8/10` trials.
3. Say `"Wait, hold on, change that"` mid-sentence -> confirm Twin audio + video stop within **`<250 ms`**.
4. In a 3+ person Google Meet, talk between humans without saying the Twin's name (`"Alex"`) -> confirm the Twin stays silent and attentive on camera, replying only when addressed.

### 9.3 EU AI Act & Recording Compliance Switches
- **Always keep `AI_DISCLOSURE_ON_JOIN=true`**: The Twin greets callers explicitly as an AI Digital Twin and displays `AI Digital Twin` on screen / `[AI]` in Google Meet bot name.
- **EU Workplace/Education Deployments:** Set **`EMOTION_PERCEPTION_ENABLED=false`** in `.env` so both browser `MediaPipe` cues and server `SenseVoice` emotion estimation are disabled while keeping expressive output active.
- **Biometric Provenance:** Never delete `twins/<id>/twin_consent_clip.mp4` or `twin_manifest.json` (`source_video_sha256` proves recorded spoken consent).

### 9.4 Troubleshooting Common Issues

| Symptom | Root Cause | Fix |
|---|---|---|
| Browser says `getUserMedia is not defined` or mic fails on remote domain | Site served over plain `http://` instead of `https://` | Use `https://app.yourdomain.com` via Caddy TLS (only `localhost` allows HTTP mic access) |
| WebRTC connects to room, then disconnects or has black video / no audio | UDP ports `50000–60000` or LiveKit TURN ports blocked, or wrong `livekit.yaml` (`use_external_ip` / `NODE_IP`) | Local Mac dev uses [livekit.yaml](file:///Users/user/Documents/Projects/LIVEAI/infra/livekit.yaml) (`use_external_ip: false` + `NODE_IP=127.0.0.1`); cloud VMs use [livekit.prod.yaml](file:///Users/user/Documents/Projects/LIVEAI/infra/livekit.prod.yaml) (`use_external_ip: true`) via [docker-compose.gpu-prod.yml](file:///Users/user/Documents/Projects/LIVEAI/infra/docker-compose.gpu-prod.yml) and open UDP ports on cloud firewall |
| `chatterbox-tts` fails install with `transformers` conflict | Installed in root venv alongside `livekit-plugins-turn-detector` | Always install/run `services/tts_server` in its own isolated project env (`uv --project services/tts_server sync`) |
| `AvatarWorker` returns `HTTP 429` on 4th concurrent call | `AVATAR_MAX_SESSIONS=3` single-GPU safety limit reached | Close stale sessions via `POST /sessions/stop` or scale out to a second GPU worker |
| Google Meet rejects bot immediately (`google_meet_knocking_disabled`) | Anonymous bot blocked by org Restricted/Trusted policy | Set up signed-in Google Workspace SAML bot account per Section 8 and add its email to the Calendar invite |
| `Attendee` bot Chrome spikes to `~400%` CPU | Software WebGL/video decode running out-of-process | Ensure `--in-process-gpu` flag is active in Attendee's browser container and provision `>=4 vCPU` per 1–2 bots |
| Twin keeps interrupting or stopping on `"mm-hmm"` | `DEEPGRAM_API_KEY` empty (falling back to plain VAD) or `min_duration` too low | Use `Deepgram Flux` (`STTv2`) or tune `min_duration` in `TurnHandlingOptions` (`0.45–0.60s`) |
