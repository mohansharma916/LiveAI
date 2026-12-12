# Building a Live AI Human: Architecture, Tool Stack, Open-Source Alternatives, Research Paper Study, Roadmap & Build Guide

**Target Product Profile (Confirmed Requirements):**
- **Call Channels:** Direct 1:1 WebRTC video/audio calls inside **our own web/mobile app**, **plus** joining **Google Meet, Zoom, and Microsoft Teams** as a live camera-on participant.
- **Product Scope:** **Live AI Human call experience only** — realistic face, expressive voice, emotional responsiveness, natural turn-taking, and cross-call memory (excluding Artie's autonomous AI-employee VM, Slack/email bots, and 3,500+ enterprise app automations).
- **Digital Twin Creation:** **Fine-tuned Digital Twins** built from **1–2 minutes of consent video + voice recording** for maximum likeness and realism.
- **Compute Strategy:** **Hybrid (Recommended)** — self-host orchestration, turn-taking, memory, and the open-source avatar/voice stack on a **single GPU (1–3 concurrent calls for Prototype / Solo Demo)** while using low-cost cloud APIs where GPU ops are heaviest — paired with a complete **100% Open-Source Zero-API alternative**.
- **Initial Language:** **English only**.

**Workspace Research Baseline Reviewed:**
- [Artie AI human in Google Meet.md](file:///Users/user/Documents/Projects/LIVEAI/reports/Artie%20AI%20human%20in%20Google%20Meet.md)
- [artie_company_and_claims.md](file:///Users/user/Documents/Projects/LIVEAI/research_notes/Artie%20AI%20human%20in%20Google%20Meet/artie_company_and_claims.md)
- [avatar_video_generation.md](file:///Users/user/Documents/Projects/LIVEAI/research_notes/Artie%20AI%20human%20in%20Google%20Meet/avatar_video_generation.md)
- [google_meet_integration.md](file:///Users/user/Documents/Projects/LIVEAI/research_notes/Artie%20AI%20human%20in%20Google%20Meet/google_meet_integration.md)
- [voice_emotion_conversation.md](file:///Users/user/Documents/Projects/LIVEAI/research_notes/Artie%20AI%20human%20in%20Google%20Meet/voice_emotion_conversation.md)

---

## 1. Executive Summary: How Artie Does It vs. How We Build It Ourselves

The existing workspace research establishes that **Artie (`artie.ai`) does not build its own AI human rendering or voice models**. Its privacy policy (effective 2026-09-30) explicitly names **Tavus** for conversational video and transcription, **Daily** for WebRTC call-room infrastructure supplied through Tavus, and **OpenRouter** (routing OpenAI, Anthropic, and Google LLMs) for reasoning. On the Tavus side, realistic presence comes from **Phoenix-4.5** (a distilled streaming diffusion-transformer animator paired with a GAN half-body renderer at ~134 ms audio-to-video, 35–40 fps), **Raven-1/2** (multimodal perception converting tone/expression/gaze into text descriptions), **Sparrow-1/2** (turn-taking transformer), **Cartesia Sonic-3** (default expressive TTS), and **Tavus PAL Meetings** (email/URL meeting bot). That rented stack prices Artie's video calls at 20 credits/min (versus 10 credits/min for voice), backed by Tavus's `$0.32–$0.59/min` commercial blended rates.

**Can we build the same caliber of Live AI Human — with fine-tuned 1–2 min Digital Twins, natural emotions, sub-1.5s latency in our own app, and Google Meet/Zoom/Teams support — at minimal cost?**

**Yes.** A single **NVIDIA RTX 4090 (24 GB VRAM)** (`~$0.34–$0.39/hr` on RunPod Community Cloud, `~$0.89/hr` Secure Cloud) or **NVIDIA L40S (48 GB VRAM)** (`~$0.44–$0.79/hr` Community, `~$1.09–$1.40/hr` Secure) can comfortably run **1–3 concurrent Live AI Human streams** using commercially permissive open-source software:
- **Recommended Hybrid Cost:** **`~$0.015–$0.025/min`** (self-hosted avatar + self-hosted TTS/orchestration + Deepgram Flux + Gemini 2.5 Flash + self-hosted Attendee Meet bot) or **`~$0.04–$0.06/min`** (if outsourcing TTS to Cartesia/ElevenLabs Flash and meeting bots to Recall.ai) — **6× to 25× cheaper than Tavus**.
- **All-Open-Source Zero-API Cost:** **`~$0.005–$0.015/min`** on 1× L40S 48 GB (self-hosting STT, LLM, TTS, Avatar, Turn-Taking, Memory, LiveKit SFU, and Attendee bot).

---

## 2. How a Live AI Human Is Possible (First-Principles Mechanics)

A convincing Live AI Human is not one giant monolithic model. Even full-duplex native speech models struggle with long-term memory and tool execution (`arXiv:2610.12802` measured recall at only **17–22%** vs **41–60%** for text-backed systems). Instead, human realism emerges from **five synchronized real-time subsystems** operating concurrently under strict latency budgets.

### 2.1 Why "Emotions" Look Real Without Feeling
Emotional realism is a **4-stage closed perception-to-expression loop**:
1. **Multimodal Perception (Hear + See the Human):**
   - Lightweight acoustic prosody/emotion classifiers (`SenseVoice` / `Emotion2Vec+`) + facial Action Unit / blendshape tracking (`MediaPipe`, 10–30 ms on CPU) + periodic vision-LLM frame checks convert *"user is speaking fast, frowning, pausing"* into a concise text state injected into the LLM prompt before the turn.
2. **LLM Delivery Scripting (Words + Micro-Behaviors):**
   - Instruction-tuned LLMs emit **~0 conversational fillers per 1,000 words** unless explicitly instructed (`arXiv:2610.11015`). System prompts instruct short 5–15 word spoken turns, occasional natural disfluencies (`"um"`, `"well"`, `"right"`), and inline acoustic/emotion tags (`[chuckle]`, `[sigh]`, `<emotion value="warm"/>`).
3. **Tag-Aware Expressive TTS (Vocal Prosody):**
   - Streaming TTS (`Chatterbox-Turbo`, `CosyVoice 2/3`, `Orpheus TTS`, or API `Cartesia Sonic-3` / `ElevenLabs v4 Turbo`) renders those inline tags into breathy laughs, sighs, warmth, pitch curves, and pace shifts in **~100–200 ms TTFA** (time to first audio).
4. **Dual-State Audio-Driven Avatar Rendering (Face, Neck, Blinking, Listening):**
   - **While Speaking:** The avatar model maps TTS audio chunks + emotion/head-motion cues into synced lip, jaw, cheek, brow, and upper-body frames at **25–40+ FPS**.
   - **While Listening:** Crucially, older avatars look robotic because they freeze during user speech. Natural avatars either run **dyadic models** conditioned on the *user's* audio stream (micro-nods, attentive brow raises) or play/blend **real listening footage** from the person's 1–2 minute training video.

### 2.2 The Two Call Channels: Own App vs. Google Meet / Zoom / Teams

```
CHANNEL A: OWN WEB / MOBILE APP (Lowest Latency: ~750–1,250 ms ear-to-ear)
[User Browser / Mobile App] <-- WebRTC (Opus + VP8/H264 via LiveKit SFU) --> [LiveKit Agent + GPU Worker]

CHANNEL B: GOOGLE MEET / ZOOM / TEAMS (Added Bot Hop: ~1,400–2,300 ms ear-to-ear)
[Meet / Zoom / Teams SFU]
       ^   |
       |   v  WebRTC (Opus 16kHz + VP8/VP9/AV1 720p)
[Headful Chrome Bot on Xvfb (Attendee / Vexa / Recall.ai)]
       ^   |
       |   v  LiveKit Room / SmallWebRTC / GStreamer+aiortc Bridge
[LiveKit Agent + GPU Worker]
```

**Why Google Meet / Zoom / Teams Requires a Browser Bot:**
- Verified against Google's own release notes ([Google Meet REST API release notes](https://developers.google.com/workspace/meet/release-notes?hl=en)): **Google offers zero official APIs to publish camera or microphone media into Meet.**
- The receive-only Meet Media API never left Developer Preview, was deprecated on **28 October 2026**, and permanently shuts down on **15 January 2027**.
- `Bots on Demand` is an allowlisted internal load-testing API for looping test video only. REST `phoneAccess` / `gatewaySipAccess` allows audio-only dial-in at best.
- Therefore, **every live AI video participant in Google Meet today (including Artie and Tavus PALs) uses a headful Chrome browser bot** running on a virtual X display (`Xvfb`), launching with flags like `--use-fake-ui-for-media-stream`, `--autoplay-policy=no-user-gesture-required`, and `--disable-blink-features=AutomationControlled`, and injecting synthetic media either via **JS `navigator.mediaDevices.getUserMedia` interception** (`Attendee`) or **OS-level PulseAudio `null-sink` + `remap-source`** (`Vexa`).

**Meeting Admission Reality:**
- **Anonymous Guest Bots** show an "unverified" circle icon, must knock, and are **automatically rejected** if a Workspace host disables knocking, sets access to Restricted/Trusted, or requires sign-in.
- **Signed-In Workspace Bots** (a dedicated paid Google Workspace user on your domain authenticated via SAML SSO, as implemented in `Attendee`) join with a real profile name/avatar and **skip the waiting room when added to the calendar invite** (capped at ~50 concurrent logins per Google account, 30 safe buffer).

### 2.3 How a Fine-Tuned Digital Twin Works From a 1–2 Min Consent Recording
Because you want **fine-tuned Digital Twins from 1–2 min video + voice recordings (highest realism)**, there are two distinct ways to achieve it — and one crucial license trap to avoid:

1. **Method 1 — Real-Video Base Loop + Fine-Tuned Latent Inpainting (`MuseTalk 1.5`, MIT) + Subtle Expression Retargeting (`LivePortrait`, MIT):**
   - From the 1–2 min consent video (split into **~60s varied expressive speech** + **~60s attentive listening/blinking/nodding** at 1080p/25–30 fps), we extract aligned 256×256 face crops + Whisper audio features and run MuseTalk 1.5's two-stage fine-tuning (perceptual + GAN + lip-sync loss) on that identity's teeth, mouth interior, and facial structure.
   - **Runtime advantage:** When the AI is *listening*, it streams the real recorded listening clips (ping-ponged smoothly at scene-matched head pose); when *speaking*, MuseTalk 1.5 inpaints only the lower-face/jaw onto the real person's high-res torso/hair/background at **30+ FPS** in **~4–6 GB VRAM**. Zero full-body AI hallucination, 100% real skin/hair/clothes!
2. **Method 2 — Streaming Distilled DiT + Portrait / Audio-Driven Full Head (`SoulX-FlashHead Model_Lite`, Apache 2.0, or `Ditto`, Apache 2.0):**
   - Generates full head turns, neck/shoulder breathing, blinks, and upper-face expressions dynamically from a portrait keyframe extracted from the 1–2 min video, running up to **96 FPS (or 3 concurrent 25+ FPS streams) on 1× RTX 4090** (`SoulX-FlashHead Model_Lite`, ~6–12 GB VRAM).
   - **Pros vs Method 1:** Generates full upper-face emotional motion (brows, eye crinkles, head nods) coupled directly to speech without needing separate base clips for every emotion. **Cons:** Slightly higher compute per stream than MuseTalk and harder to preserve hyper-specific background/torso details without fine-tuning (`SoulX-FlashHead` supports fine-tuning recipes on custom datasets, though per-user 1-min LoRA fine-tuning is heavier than MuseTalk).
3. **Why NOT 3D Gaussian Splatting (`TalkingGaussian`, `GaussianTalker`, `InsTaG`) for Commercial Launch:**
   - Even though 3DGS renders at **60–120+ FPS** from 1–5 min video (or seconds with `InsTaG`), **all major open-source 3DGS talking-head repos (`Fictionarry/TalkingGaussian`, `Fictionarry/InsTaG`, `cvlab-kaist/GaussianTalker`) carry research-only / non-commercial licenses**, and Tavus itself migrated *away* from 3DGS (`Phoenix-4`) to distilled streaming DiT + GAN (`Phoenix-4.5`) in Sep 2026 because 3DGS struggled with torso seams and failed to train on many identities.

**Voice Cloning From the 1–2 Min Recording:**
- **Fastest Zero-Shot / Reference-Prompted (no training wait, ~150–200 ms TTFA):** `Chatterbox-Turbo` (MIT, 350M, native `[laugh]`/`[chuckle]`/`[cough]` tags, ~3–4 GB VRAM) or `CosyVoice 2 / Fun-CosyVoice 3` (Apache 2.0, ~150 ms causal flow-matching streaming, ~4–6 GB VRAM).
- **Highest Likeness 1-Minute Fine-Tuning:** `GPT-SoVITS` (MIT, explicitly supports 1-min few-shot fine-tuning for stronger speaker timbre & prosody match than 5–10s zero-shot, ~0.014 RTF on RTX 4090; requires sentence-level chunking for <350 ms TTFA) or LoRA fine-tuning `Orpheus TTS 3B` (Apache 2.0 code / Llama 3.2 weights, ~130–150 ms TTFB under vLLM/SGLang, rich `<laugh>`/`<sigh>`/`<gasp>` tags).

### 2.4 Real-World End-to-End Latency Budget
Do **not** mistake component TTFA/TTFB for what the human listener hears. `arXiv:2611.19118` proved that **framework-reported metrics understated listener-side wait by 9% (Pipecat) to 22% (LiveKit)**!

| Stage | Own App (Direct LiveKit WebRTC) | Google Meet / Zoom (Bot Hop) | Optimization Lever |
|---|---:|---:|---|
| Mic + Opus Encode + Ingress + Jitter | `60–110 ms` | `120–220 ms` | Direct WebRTC; skip screen-capture via LiveKit bot bridge |
| Streaming STT + End-of-Turn (EOT) | `150–300 ms` | `150–300 ms` | Deepgram Flux `EagerEndOfTurn` or Silero VAD + Smart Turn v3 / VoxTurn |
| Pre-Turn Memory Recall (`Mem0`) | `0 ms` (parallel / `<350 ms` cap) | `0 ms` (parallel / `<350 ms` cap) | Async background fetch + hard timeout (never tool-call!) |
| Fast Non-Reasoning LLM TTFT | `200–380 ms` | `200–380 ms` | `Gemini 2.5 Flash` / `GPT-4.1-mini` / Groq / co-located vLLM; prompt caching |
| Sentence Chunk + Streaming TTS TTFA | `100–180 ms` | `100–180 ms` | Persistent WebSocket / local `Chatterbox-Turbo` / `CosyVoice 3` |
| Avatar First Frame + Video Encode | `90–180 ms` | `140–250 ms` | `MuseTalk 1.5` or `SoulX-FlashHead Model_Lite` (`torch.compile`) |
| Egress + Client/Meet Jitter Buffer | `60–110 ms` | `150–300 ms` | Co-locate GPU & LiveKit SFU in same region (`us-east` / `eu-west`) |
| **Total Ear-to-Ear Median Target** | **`~750–1,250 ms`** | **`~1,200–1,800 ms`** | **Sub-1.5s feels natural; >2.5s feels sluggish** |

---

## 3. Intensive Study of Published Research Papers (2020–2026)

Every architectural choice in this document is grounded in the primary research literature below. Papers flagged as gaps in the initial workspace notes (`Wav2Lip`, `SadTalker`, `EMO`, `Hallo3`, `EchoMimic`, `Loopy`, `OmniHuman`, `ER-NeRF`, `TalkingGaussian`, `InsTaG`, `arXiv:2609.19334`, etc.) have been directly studied and verified.

### 3.1 Stream 1 — Talking-Head Foundations, Latent Inpainting & Implicit Keypoints

| Paper & arXiv / Venue | Core Architecture & Method | Verified Quantitative Findings | Open-Source / License | Engineering Verdict |
|---|---|---|---|---|
| **Wav2Lip** ([arXiv:2008.10010](https://arxiv.org/abs/2008.10010), ACM MM 2020) | U-Net generator mapping Mel-spectrograms + masked face frames, trained adversarially against a **frozen pretrained SyncNet lip-sync discriminator**. | Defined LSE-D / LSE-C sync metrics; natively limited to `96×96` mouth crops leading to blurry teeth/chin artifacts in HD calls. | Open-source (non-commercial LRS2 dataset/weights restrictions) | **Baseline/Eval only** (use SyncNet for evaluation; obsolete as renderer). |
| **SadTalker** ([arXiv:2211.12194](https://arxiv.org/abs/2211.12194), CVPR 2023) | Maps audio to 3DMM expression coefficients (**ExpNet**) + head pose (**PoseVAE**) -> 3D implicit keypoints -> 3D-aware face renderer. | Prevents 2D warping drift, but produces stiff neck/shoulder regions and sub-real-time speed without heavy optimization. | Open-source (Apache 2.0 code; check model weights) | **Superseded** by LivePortrait / Ditto / SoulX-FlashHead. |
| **VASA-1** ([arXiv:2404.10667](https://arxiv.org/abs/2404.10667), NeurIPS 2024, Microsoft) | Diffusion transformer generating holistic facial dynamics + 3D head/gaze motions inside a **disentangled expressive face latent space** from a single image + audio. | **`512×512` at up to `40 FPS` online (`45 FPS` batch) with `~170 ms` preceding latency on 1× RTX 4090**. | **Closed weights** (not released publicly) | **Reference blueprint** for motion-latent separation; replicated openly by Ditto/INFP. |
| **LivePortrait** ([arXiv:2407.03168](https://arxiv.org/abs/2407.03168), Kuaishou, Jul 2024) | Non-diffusion **implicit keypoint** animation trained on **~69M frames**; Stage 2 freezes base decoder and trains **stitching + lip/eye retargeting MLPs** to blend seamlessly back into full portraits. | **`12.8 ms/frame` (~78 FPS)** on 1× RTX 4090 in pure PyTorch! Requires driving motion/video (not audio-only without an audio-to-motion front-end like JoyVASA). | **MIT License** (code & weights; swap out `InsightFace buffalo_l` detector for clean commercial use!) | **Essential helper** for subtle idle blinking, micro-expressions, and gaze retargeting. |
| **MuseTalk / MuseTalk 1.5** ([arXiv:2410.10122](https://arxiv.org/abs/2410.10122), Tencent LyraLab, 2024–2025) | **Single-step latent-space inpainting** inside `ft-mse-vae` using multi-scale Whisper audio cross-attention + spatio-temporal pose-matched reference sampling; **v1.5** adds two-stage perceptual, GAN & sync losses. | **`256×256` face inpainting at `30+ FPS` on Tesla V100** (higher on RTX 4090); ~4–6 GB VRAM; supports fine-tuning on custom video. | **MIT License** | **Top Hybrid/OSS Pick #1** when paired with 1–2 min recorded real-person listening/speaking base loops. |
| **Offline Cinema Diffusion (`EMO`, `Hallo3`, `EchoMimic`, `Loopy`, `OmniHuman-1.5`)** | Full-frame U-Net or Diffusion Transformer (DiT) audio-to-video synthesis generating full upper-body gestures, micro-expressions, and lighting. | Stunning quality, but **`<5–20 FPS`** (`EMO <10 FPS`, `Hallo3 5–15 FPS`, `EchoMimic 10–20 FPS`, `OmniHuman` non-real-time). | Mixed (Apache/MIT/research) | **Unusable for live calls** directly; must be distilled (see Stream 3). |

### 3.2 Stream 2 — Per-Identity 3D NeRF & 3D Gaussian Splatting (1–5 Min Digital Twins)

| Paper & arXiv / Venue | Core Architecture & Method | Verified Quantitative Findings | Open-Source / License | Engineering Verdict |
|---|---|---|---|---|
| **ER-NeRF** ([arXiv:2307.09323](https://arxiv.org/abs/2307.09323), ICCV 2023) & **SyncTalk** (CVPR 2024) | Region-aware triplane hash-grid NeRF decomposing head, torso, and audio attention for person-specific training. | ~0.5–1 hr training per person; ~15–30+ FPS rendering on RTX 3090/4090; prone to neck/torso seam artifacts. | Research / academic repos | **Superseded** by 3DGS & distilled DiTs. |
| **GaussianTalker** ([arXiv:2404.16012](https://arxiv.org/abs/2404.16012), ACM MM 2024, KAIST) | Canonical 3D Gaussian Splatting (3DGS) head deformed per frame by a spatial-audio attention module predicting per-Gaussian attribute offsets. | **Up to `120–130 FPS`** rendering on RTX 3090 / A6000; trains on 3–5 min video in under an hour to a few hours. | `cvlab-kaist/GaussianTalker` — **Research license** | **Not commercially usable as-is** without license clearance. |
| **TalkingGaussian** ([arXiv:2404.15264](https://arxiv.org/abs/2404.15264), ECCV 2024) | Decomposes face vs inside-mouth 3D Gaussians for crisp teeth/lip motion using structure-persistent deformation fields. | **`>60 FPS`** real-time inference; trains in **~1–2 hours** on 25 FPS talking video (~24 GB VRAM training). | `Fictionarry/TalkingGaussian` — **Research-only license** | **High legal risk** for commercial SaaS; torso seam challenges. |
| **InsTaG** (CVPR 2025) | Identity-free multi-subject 3DGS pretraining + rapid per-identity adaptation from **just 5+ seconds of video** using 3DMM/Sapiens priors. | Real-time 3DGS rendering with minutes-long adaptation instead of hours; ~24 GB VRAM for preprocessing/training. | `Fictionarry/InsTaG` — **Research-only license** | **Study for algorithm ideas only**; license prohibits commercial deployment. |
| **GaussianEmoTalker** ([arXiv:2607.00959](https://arxiv.org/abs/2607.00959), 2026) | Two-stage neutral GaussianBlendshapes + audio-driven and emotion-conditioned residual 3D Gaussian deformation. | Real-time emotional 3DGS synthesis; ~1–2 hr training per identity. | Academic preprint | Confirms industry shift toward explicit emotion blendshape/latent residuals. |

> **Key Lesson from Tavus Phoenix-4 -> Phoenix-4.5:** Tavus shipped 3DGS in Phoenix-4 (Feb 2026) and abandoned it just 7 months later in Phoenix-4.5 (Sep 2026) because 3DGS failed to train cleanly on too many real-world videos (64% of failing Phoenix-4 identities succeeded on Phoenix-4.5) and required awkward pasting onto recorded torso footage.

### 3.3 Stream 3 — 2024–2026 Streaming Diffusion, Flow-Matching & Dyadic Listening Avatars

| Paper & arXiv / Venue | Core Architecture & Method | Verified Quantitative Findings | Open-Source / License | Engineering Verdict |
|---|---|---|---|---|
| **Ditto** ([arXiv:2411.19509](https://arxiv.org/abs/2411.19509), ACM MM 2025, Ant Group) | Separates **identity-agnostic motion-space diffusion** (DiT conditioned on HuBERT audio + explicit emotion/pose signals) from neural rendering/stitching. | Real-time streaming with **TensorRT 8.6.1** support; low first-frame delay; fits A100 and RTX 4090 with TensorRT. | `antgroup/ditto-talkinghead` — **Apache 2.0** (verify HuBERT/face-detector deps) | **Strong OSS option** when controllable emotion/pose signals are needed. |
| **INFP** ([arXiv:2412.04037](https://arxiv.org/abs/2412.04037), ByteDance, Dec 2024) | **Dyadic conversational head**: Stage 1 learns low-dim conversational motion latents; Stage 2 maps **two-way (agent + user) audio** to motion latents so the avatar seamlessly alternates speaking & listening without manual state switching. | **`>40 FPS` on Tesla A10**; derivative pipelines reach `~45 FPS` @ `512×512` (`~140–215 ms` initial latency) on RTX 4090D; introduced **DyConv** dataset. | Paper / project page (verify weights release) | **Architectural gold standard** for avoiding frozen "listening" stares. |
| **READ** ([arXiv:2508.03457](https://arxiv.org/abs/2508.03457), Aug 2025) | **Asynchronous Noise Scheduler (ANS)** decoupling diffusion denoising step progress from real-time streaming audio chunks inside an A2V-DiT. | Eliminates chunk-boundary buffering pauses for continuous real-time frame emission. | Research preprint | Explains how streaming DiTs avoid waiting for whole audio buffers. |
| **REST** ([arXiv:2512.11229](https://arxiv.org/abs/2512.11229), Dec 2025) | **ID-Context Caching** (computes static identity KV features once) + **Asynchronous Streaming Distillation (ASD)**. | Cuts per-frame attention cost sharply for end-to-end streaming talking heads. | Research preprint | Key technique behind sub-200ms streaming DiTs. |
| **StreamAvatar** ([arXiv:2512.22065](https://arxiv.org/abs/2512.22065), Dec 2025) | Adapts non-causal video diffusion into causal streaming via **Autoregressive Distillation** (**Reference Sink** + **Reference-Anchored Positional Re-encoding [RAPR]**) + **Adversarial Refinement** for infinite speaking & listening. | Prevents long-horizon identity drift across multi-minute calls while keeping real-time latency. | Research preprint / project | Blueprint for infinite-length calls without face drift. |
| **DyStream** ([arXiv:2512.24408](https://arxiv.org/abs/2512.24408), Dec 2025) | **Flow-matching autoregressive** model conditioned on dyadic (two-speaker) audio for continuous speaker-listener reactions. | Smooth real-time frame rates with zero turn-transition freeze. | Research preprint | Validates flow-matching + autoregression for dyadic calls. |
| **SoulX-FlashTalk** ([arXiv:2512.23379](https://arxiv.org/abs/2512.23379), Dec 2025, Soul AI Lab) | **14B** streaming audio-driven avatar via **Self-Correcting Bidirectional Distillation**. | **`0.87s` startup latency, `32 FPS`** on 8× H800/H100; requires `40–64 GB VRAM` single-GPU. | **Apache 2.0** | Too heavy for 1× RTX 4090; enterprise multi-GPU tier. |
| **SoulX-FlashHead** ([arXiv:2602.07449](https://arxiv.org/abs/2602.07449), Feb 2026, Soul AI Lab) | **1.3B** unified DiT using **Streaming-Aware Spatiotemporal Pretraining**, **Temporal Audio Context Cache**, channel-wise ref-latent concat, and **Oracle-Guided Bidirectional Distillation** (`Lite` uses LTX-Video VAE; `Pro` uses Wan VAE). | **`Model_Lite` hits up to `96 FPS` (or `3 concurrent 25+ FPS streams`) on 1× RTX 4090 (24 GB)**! Component times: `~193 ms` DiT + `~192 ms` VAE; `~6–12 GB VRAM`; `Model_Pro` runs `10.8 FPS` on 4090. | **Apache 2.0** (natively integrated in **OpenAvatarChat**) | **Top Hybrid/OSS Pick #2**: Best single-GPU full-head + upper-body infinite streamer! |
| **LiveAvatar** (`Alibaba-Quark/LiveAvatar`, ECCV Spotlight) | **14B** Wan-based diffusion with **4-step DMD** + **Timestep-Forcing Pipeline Parallelism (TPP)**. | **`45 FPS`** across `5× H800` GPUs. | **Apache 2.0** | Multi-GPU datacenter scale only (not 1× RTX 4090). |
| **TurboTalk** ([arXiv:2604.14580](https://arxiv.org/abs/2604.14580), Apr 2026) | Two-stage progressive distillation: **4-step DMD -> 1-step adversarial student** with self-compare loss. | Achieves **1-step real-time** audio-driven diffusion avatar generation. | Research preprint | Shows the trajectory toward 1-step full-frame DiTs. |
| **DynaForcing** ([arXiv:2608.17707](https://arxiv.org/abs/2608.17707), Aug 2026) | Fixes **dynamic collapse** (avatars looking sharp but freezing motion) in self-forcing DMD via Hybrid Forcing, Dynamics-Aware Reward Regularization, and Reference Perturbation. | Restores lively head/facial dynamics inside distilled streaming models. | Research preprint | Explains why naive 1-step distilled models go stiff without dynamics regularization. |
| **Decoupled Self-Forcing Distillation** ([arXiv:2609.10317](https://arxiv.org/abs/2609.10317), Sep 2026) | Two-stream causal pipeline: lightweight causal AR transformer predicts low-dim motion latents -> frozen diffusion renderer outputs pixels. | Combines motion-latent speed with diffusion texture richness. | Research preprint | Mirrors Tavus Phoenix-4.5 & Anam Cara-3's two-stage architecture. |

### 3.4 Stream 4 — Full-Duplex Voice, Split-Brain Tool/Memory & Real-World Latency Studies

| Paper & arXiv / Venue | Core Architecture & Method | Verified Quantitative Findings | Open-Source / License | Engineering Verdict |
|---|---|---|---|---|
| **Moshi** ([arXiv:2410.00037](https://arxiv.org/abs/2410.00037), Kyutai, Sep 2024) | Full-duplex speech-text foundation model modeling user + agent streams in parallel over **Mimi 12.5 Hz** neural audio codec + **Inner Monologue** (time-aligned text tokens before audio). | **`160 ms` theoretical / `~200 ms` practical latency**; `16–24 GB VRAM` (7B); no rigid turn-taking dead air. | **MIT / Apache / CC** (`kyutai/moshi`) | Great duplex timing, but **weak memory & fixed voice**; combine or keep cascaded for Digital Twins. |
| **PersonaPlex** ([arXiv:2602.06053](https://arxiv.org/abs/2602.06053), NVIDIA, Jan 2026) | Built on Moshi with a **Hybrid System Prompt**: forces text persona prompt onto text channel while silent, then conditions on an **audio voice prompt** for zero-shot voice cloning. | **Full-Duplex-Bench Dialog Naturalness MOS `3.90` vs `3.11` (Moshi)**; `~14–16 GB VRAM` (7B, 24 kHz audio). | Code: **MIT**; Weights: **NVIDIA Open Model License** | Strongest open full-duplex front-end if paired with a text backend (see `2609.19334`). |
| **Frontend-Backend Architecture for Tool Calls in Full-Duplex Speech Models** ([arXiv:2609.19334](https://arxiv.org/abs/2609.19334), NVIDIA, Sep 2026) | Lightweight full-duplex speech frontend emits a **delegation token** + streaming ASR transcript -> **heavy text backend LLM** runs reasoning/memory/tools -> injects result back via **prefill-and-repeat** while preserving turn flow. | Solves full-duplex models' inability to run tools/long-context accurately without breaking overlap/interruptions. | Research paper (NVIDIA) | **Blueprint for Phase 2+ full-duplex upgrade** (same split pattern as GPT-Live-1 & Hume EVI 3). |
| **Sesame CSM** ([sesame.com/research](https://sesame.com/research), Feb 2025) | Dual Llama-style transformers over Mimi split-RVQ tokens (1B backbone predicts semantic codebook 0; 100M decoder predicts acoustic codebooks), conditioned on 90s audio+text history. | Solves the "one-to-many" prosody problem; `~4–8 GB VRAM` for `csm-1b`; does not model turn-taking itself. | `sesame/csm-1b` — **Apache 2.0** (Llama-3.2 base terms apply) | Useful conversational TTS, though `CosyVoice 3` / `Chatterbox-Turbo` give better explicit tag control + cloning. |
| **People Making Conversation** ([arXiv:2610.12802](https://arxiv.org/abs/2610.12802), Bastani & Modarressi, NeurIPS 2026 Workshop) | Tested GPT Realtime, Gemini 3.1 Flash Live, Grok Voice, PersonaPlex, and Moshi on **427 pauses and 482 turn ends** from unscripted human dialogues. | Hosted S2S APIs interrupt at almost every pause (`~1–4s` silence VAD / `~8s` semantic); only Moshi/PersonaPlex wait and interrupt at human speed, **BUT full-duplex models recall only `17–22%` of conversation vs `41–60%` for hosted text-backed models!** | Evaluation benchmark | **Decisive proof** that a Live AI Human needs **text-backed LLM + pre-turn memory injection**, NOT standalone audio-only S2S! |
| **Spanish Phone Negotiation Study** ([arXiv:2611.19118](https://arxiv.org/abs/2611.19118), Moran et al., Nov 2026) | External listener-side audio measurement across **231 live phone calls** (77 each: Pipecat cascade, LiveKit cascade, GPT-Live). | Median listener wait: **`2,616 ms` (Pipecat)**, **`3,090 ms` (LiveKit)**, **`2,444.8 ms` (GPT-Live)**. Framework logs **understated wait by `9–22%`**. Default Pipecat/LiveKit halted on **`26/28` and `21/22` backchannels (`"ajá"`)**! Tool calls added **`0.9–1.1 s`**. WER `1.47%` (GPT-Live) vs `4.93–6.03%` (cascades). | Benchmark methodology | **CRITICAL:** Never deploy default VAD! Must enable adaptive backchannel filtering + never put memory/tool lookups in synchronous critical path. |

### 3.5 Stream 5 — End-of-Turn Detection, Backchannels, Disfluencies & Conversational Naturalness

| Paper & arXiv / Venue | Core Architecture & Method | Verified Quantitative Findings | Open-Source / License | Engineering Verdict |
|---|---|---|---|---|
| **VoxTurn** ([arXiv:2610.21150](https://arxiv.org/abs/2610.21150), Xiao, Oct 2026) | **0.8B speech LLM** answering multiple turn-taking tasks (EOT, backchannel vs barge-in, continuation) in a **single pass** using a block-isolating attention mask. | **`11.5%` English false cut-off at `300 ms` budget** (`19.9%` across 14 languages); **`8.3 ms/decision`**! In framework replay: Smart Turn v3 cut off `45.3%` (`1.32s` avg delay) and LiveKit v1-mini cut off `18.0%` (`0.73s`) vs VoxTurn `16.7%` (`0.36s`). | Paper / benchmark | Proves multi-task acoustic+semantic EOT vastly beats plain silence VAD and default Smart Turn configs. |
| **Voice-Light** ([arXiv:2609.20995](https://arxiv.org/abs/2609.20995), Braun, Sep 2026) | Full-duplex cascaded voice agent with causal adapters, learned turn-taking, and **speculative response generation**. | **`758 ms` median latency** from final VAD endpoint to first server audio packet! Also showed Smart Turn v3.2 (`684 ms` mean) and LiveKit v1-mini (`654 ms`) struggled to beat tuned Silero baselines on joint latency/accuracy gates. | `BertilBraun/Voice-Light` (CC-BY-4.0 paper; check base dep licenses) | Adopt **speculative generation** (start LLM prefill on early EOT, cancel cleanly on `TurnResumed`). |
| **Hierarchical EOT with Primary Speaker Segmentation** ([arXiv:2603.13379](https://arxiv.org/abs/2603.13379), Helwani et al., Meta, Mar 2026) | Tracks and isolates the **primary speaker** from background crosstalk before running a hierarchical EOT classifier. | Cuts false turn triggers from room noise/crosstalk; measured Smart Turn median detection at `900 ms` (precision-oriented). | Research paper | Essential architecture concept for **multi-party Google Meet/Zoom** rooms. |
| **Prompts vs Rules: Auditing Speech Naturalness in Voice Simulators** ([arXiv:2610.11015](https://arxiv.org/abs/2610.11015), Oct 2026) | Audits filler usage (`"um"`, `"uh"`) and turn realism across instruction-tuned LLMs. | Unprompted RLHF LLMs produce **`~0 fillers per 1,000 words`**; naive prompting causes LLMs to **unnaturally front-load fillers** at turn start. | Research paper | Enforce strict mid-turn/natural placement rules and rate caps (`0–1` filler per 2–3 turns) in system prompt + post-processor. |
| **Talking to...uh...um...Machines** ([arXiv:2507.18315](https://arxiv.org/abs/2507.18315), ACM CUI Jul 2025) & **ACM CHI 2025** ([doi:10.1145/3706598.3714228](https://dl.acm.org/doi/10.1145/3706598.3714228)) | Human-subject experiments on disfluent speech agents, backchannels, interruptions, and partner modeling (PMQ). | Supporting **backchannels + barge-in** significantly boosts naturalness, and short predefined fillers mask generation delay; however, excessive `"uh/um"` lowers perceived competence (`Jeong et al.`). | Academic HCI studies | Use **brief spoken acknowledgments** (`"Mm-hm, got it —"` / `"Good question, let me think..."`) sparingly to mask `>800 ms` waits rather than spamming `"um"`. |

---

## 4. Complete Tool Stack: Commercial/Hybrid vs. All-Open-Source Alternatives

### 4.1 Layer-by-Layer Tool Matrix & License Audit

> [!WARNING]
> **Critical Commercial License Audit:** Never blindly deploy academic repos! `TalkingGaussian`, `InsTaG`, and `GaussianTalker` are **research-only (non-commercial)**; `Fish Speech` weights carry a **non-commercial research license**; `LiveKit turn-detector` weights are **restricted to LiveKit Agents**; `LivePortrait` is MIT but bundles `InsightFace buffalo_l` (non-commercial — swap face detection to `MediaPipe` Apache 2.0!). All items marked **SAFE** below allow commercial deployment.

| Pipeline Layer | What Tool We Need For | Best Commercial / Hybrid Tool (Low Ops, Fast) | Best 100% Open-Source Alternative (Zero API Cost) | License (OSS) | Hardware / Latency |
|---|---|---|---|---|---|
| **1. WebRTC SFU & NAT Traversal** | Own web/mobile 1:1 video+audio calls | **LiveKit Cloud** or **Daily** (`~$0.004–$0.006/min`) | **LiveKit Server** (`livekit/livekit`) + **coturn** (`coturn/coturn`) | **Apache 2.0** + **BSD-3** (**SAFE**) | CPU only (~1–2 vCPU for 3 calls), `<30 ms` SFU hop |
| **2. Meeting Bot Bridge** | Join Google Meet / Zoom / Teams as camera-on participant | **Recall.ai** (`$0.50/hr` = `$0.0083/min`; `$0.25/hr` startup) with `output_media.camera.kind: "livekit"` | **Attendee** (`attendee-labs/attendee`) or **Vexa** (`Vexa-ai/vexa`) + Google Workspace SAML account | **MIT** (Attendee) / **Apache 2.0** (Vexa) (**SAFE**) | CPU only (`~2–4 vCPU`, `4 GB RAM` per Chrome bot with `--in-process-gpu`) |
| **3. Agent Orchestrator** | Frame streaming, async barge-in flush, room lifecycle | **LiveKit Agents** (self-hosted worker) or **Pipecat** | **LiveKit Agents** (`livekit/agents`) or **Pipecat** (`pipecat-ai/pipecat`) or **OpenAvatarChat** (`HumanAIGC-Engineering/OpenAvatarChat`) | **Apache 2.0** (LiveKit/OAC) / **BSD-2** (Pipecat) (**SAFE**) | CPU (`~0.5–1 vCPU`), `<20 ms` pipeline overhead |
| **4. VAD & Turn-Taking** | Speech detection, semantic EOT, backchannel vs interruption | **Deepgram Flux** (`EagerEndOfTurn` / `TurnResumed`) + **LiveKit Adaptive Interruption** | **Silero VAD** + **Pipecat Smart Turn v3** + **LiveKit `turn-detector`** (inside LiveKit Agents) / **VoxTurn** | **MIT** (Silero) / **BSD-2** (Smart Turn) / **LiveKit Model License** (**SAFE in LiveKit**) | CPU / ONNX (`<1 ms` Silero, `~30 ms` Smart Turn) |
| **5. Streaming STT** | Low-latency transcription + speaker separation | **Deepgram Flux** (`$0.0065/min` English) or **Nova-3** (`$0.0048–$0.0077/min`) or **ElevenLabs Scribe v3 Live** (`~150 ms`) | **Kyutai STT 1B** (`kyutai/stt-1b-en_fr`), **NVIDIA Parakeet-TDT-0.6B**, or **WhisperLiveKit** + **Faster-Whisper** | **CC-BY-4.0** (Kyutai/Parakeet) / **Apache 2.0** (WLK) / **MIT** (FW) (**SAFE**) | `2–4 GB VRAM`; Kyutai `~500 ms` delay; Whisper streaming `~0.8–1.5s` |
| **6. Perception & Emotion Sensing** | Detect user facial mood, gaze, vocal tone & engagement | **Gemini 2.5 Flash** (periodic frame + audio check) or **Tavus Raven** | **MediaPipe Face Blendshapes** (visual AUs) + **SenseVoice-Small / Emotion2Vec+** (audio SER) or **Qwen2.5-Omni-7B AWQ** | **Apache 2.0** (MediaPipe/Qwen) / **FunASR Model License** (commercial allowed per terms) | MediaPipe: CPU `<500 MB` (`10–30 ms`); SenseVoice: `~1 GB VRAM` |
| **7. LLM Conversational Brain** | Persona, dialogue, inline `[laugh]` tags, fast non-thinking replies | **Gemini 2.5 Flash** (`$0.30/$2.50` /1M) or **GPT-4.1-mini** (`$0.40/$1.60` /1M) or **Groq** (`$0.17/$0.36` /1M) | **vLLM** or **SGLang** serving **Qwen3-8B / Llama-3.3-8B / Nemotron** (FP8/AWQ) | **Apache 2.0** (vLLM/Qwen) / **Llama Community** (**SAFE**) | API: `0 GB VRAM` (`200–400 ms` TTFT); Local 8B AWQ: `~6–8 GB VRAM` |
| **8. Cross-Call Memory** | Remember user facts/preferences across meetings | **Mem0 Cloud** or **Zep Cloud** | **Mem0** (`mem0ai/mem0`) + **Qdrant** / **PostgreSQL + pgvector**, or **Letta** (`letta-ai/letta`) | **Apache 2.0** (**SAFE**) | CPU/RAM (`~1 GB`); **must run pre-turn with `<400 ms` hard timeout** |
| **9. Expressive TTS & 1–2 Min Voice Clone** | Realistic cloned voice with emotion & paralinguistic tags | **ElevenLabs v4 Turbo / Flash** (`$0.04/1k chars`, `~100 ms` TTFA) or **Cartesia Sonic-3** (`~90–166 ms` TTFA) | **Chatterbox-Turbo** (350M, `[laugh]`, `~150–200 ms`) or **CosyVoice 2/3** (`~150 ms`) or **GPT-SoVITS** (1-min fine-tune) or **Orpheus-3B** | **MIT** (Chatterbox/GPT-SoVITS) / **Apache 2.0** (CosyVoice/Orpheus code) (**SAFE**) | Chatterbox: `~3–4 GB VRAM`; CosyVoice: `~4–6 GB VRAM`; Orpheus 3B Q4/FP8: `~6–8 GB` |
| **10. Real-Time Avatar Engine (1–2 Min Twin)** | Photoreal lip-sync, head motion, blinking & listening | **Tavus Phoenix-4.5** (`$0.32–$0.59/min`) / **Anam Cara-4** (`$0.16–$0.24/min`) | **SoulX-FlashHead `Model_Lite`** (1.3B, up to `96 FPS`) OR **MuseTalk 1.5 + Real Listening Video Loop (+ `LivePortrait`)** OR **Ditto** | **Apache 2.0** (FlashHead/Ditto) / **MIT** (MuseTalk/LivePortrait) (**SAFE**) | FlashHead Lite: `~6–12 GB VRAM` (`25–96 FPS` on 4090); MuseTalk 1.5: `~4–6 GB VRAM` (`30+ FPS`) |
| **11. Compliance, Noise & Telemetry** | Denoising, AI watermark/disclosure, ear-to-ear logging | **Krisp SDK** + **Cloudflare/RunPod Secure** | **RNNoise / DeepFilterNet** (denoise) + **FFmpeg / invisible-watermark** + **Prometheus/Grafana** | **BSD / MIT / Apache 2.0** (**SAFE**) | CPU (`<100 MB` RAM) |

---

### 4.2 Recommended Architecture #1: The Optimal Hybrid Stack (1× RTX 4090 — 1 to 3 Concurrent Calls)

Because you chose **Hybrid (self-host orchestration, turn-taking, and avatar; low-cost APIs where GPU ops are heavy)** at **1–3 concurrent calls on a single GPU**, offloading **STT** (`Deepgram Flux`) and **LLM** (`Gemini 2.5 Flash` or `GPT-4.1-mini`) to ultra-fast APIs frees **~10–14 GB of GPU VRAM**! That lets **1× RTX 4090 (24 GB VRAM)** comfortably run **up to 3 concurrent high-realism video avatar + cloned TTS streams** at `~$0.015–$0.025/min` total!

#### Single RTX 4090 (24 GB VRAM) Memory & Concurrency Budget (Hybrid Stack)

| Resident GPU Workload | Path 1: MuseTalk 1.5 + Real Video Loop + Chatterbox-Turbo | Path 2: SoulX-FlashHead (`Model_Lite`) + Chatterbox-Turbo |
|---|---|---|
| **Streaming STT & LLM** | Offloaded to APIs (`Deepgram Flux` + `Gemini 2.5 Flash`) -> **`0 GB VRAM`** | Offloaded to APIs (`Deepgram Flux` + `Gemini 2.5 Flash`) -> **`0 GB VRAM`** |
| **Perception (`MediaPipe` + `SenseVoice-Small`)** | `MediaPipe` on CPU (`0 GB`) + `SenseVoice-Small` shared (`~1.0 GB VRAM`) | `MediaPipe` on CPU (`0 GB`) + `SenseVoice-Small` shared (`~1.0 GB VRAM`) |
| **Cloned Expressive TTS (`Chatterbox-Turbo` MIT or `CosyVoice 3` Apache 2.0)** | Shared worker (`~3.5–5.0 GB VRAM`, batched across 1–3 calls) | Shared worker (`~3.5–5.0 GB VRAM`, batched across 1–3 calls) |
| **Avatar Renderer (per active call)** | `MuseTalk 1.5` (`~4.5 GB` base + `~1.5 GB`/extra stream) -> **`~7.5–9.0 GB` for 3 calls** | `SoulX-FlashHead Model_Lite` (`~6–9 GB` base; supports up to **3 concurrent 25+ FPS streams** on 1× 4090) -> **`~14–16 GB` for 3 calls** |
| **Total Peak VRAM (3 Concurrent Calls)** | **`~13–15 GB / 24 GB`** (9+ GB safety margin — rock-solid!) | **`~19–22 GB / 24 GB`** (tight for 3 calls; offload TTS to Cartesia/ElevenLabs API for `~15 GB`!) |

> [!TIP]
> **Pro Hybrid Tip for 3 Concurrent Streams on 1× RTX 4090:** If you pick **SoulX-FlashHead `Model_Lite`** (highest zero-shot upper-body animation quality) and hit `~20 GB` VRAM at 3 concurrent streams, temporarily route TTS to **ElevenLabs Flash v4** or **Cartesia Sonic-3** (`~$0.02–$0.04/min`) or step up to **1× L40S (48 GB)** (`~$0.44–$0.79/hr` on RunPod Community) so every single model fits with 25+ GB headroom!

---

### 4.3 Architecture #2: The 100% Open-Source Zero-API Alternative

If your priority is **zero third-party AI APIs, strict data sovereignty, and absolute minimum variable cost at higher utilization**, run everything on **1× NVIDIA L40S (48 GB VRAM)** (`~$0.44–$0.79/hr` Community / `~$1.09–$1.40/hr` Secure on RunPod):

| Component | 100% Open-Source Stack on 1× L40S (48 GB) | VRAM Allocation |
|---|---|---|
| **LLM Brain (`vLLM` / `SGLang`)** | `Qwen3-8B` or `Llama-3.3-8B-Instruct` (FP8/AWQ quantized, 4096 ctx) | `~7–9 GB` |
| **Streaming STT** | `Kyutai STT 1B` (`en_fr`, `CC-BY 4.0`) or `Parakeet-TDT-0.6B` (`CC-BY 4.0`) | `~2.5–4 GB` |
| **Cloned TTS** | `CosyVoice 3` (Apache 2.0) or `Chatterbox-Turbo` (MIT) or `GPT-SoVITS` (MIT) | `~4–6 GB` |
| **Avatar Engine (1–3 calls)** | `SoulX-FlashHead Model_Lite` (Apache 2.0) or `MuseTalk 1.5` (MIT) | `~8–16 GB` |
| **Audio/Visual Emotion Perception** | `SenseVoice-Small` / `Emotion2Vec+` (GPU) + `MediaPipe` (CPU) | `~1–2 GB` |
| **CPU Services (Same Host or Companion CPU VM)** | `LiveKit Server` + `coturn` + `LiveKit Agents` + `Silero VAD` + `Smart Turn v3` + `Mem0/Qdrant` + `Attendee` Meet Bot | `0 GB VRAM` (`8–16 GB RAM`) |
| **Total VRAM (1–3 Concurrent Calls)** | **`~23–37 GB / 48 GB VRAM`** | Fits cleanly on **1× L40S (48 GB)**! |

---

### 4.4 True Cost Comparison Table (Per Minute of Live Video Call)

Calculations assume RunPod GPU rates observed in Section 4 (`RTX 4090` `$0.39/hr` Community / `$0.89/hr` Secure; `L40S` `$0.60/hr` avg Community / `$1.25/hr` Secure), amortized across **2 average concurrent calls** (or **1 solo active call** in parentheses), plus typical ~120 agent words/min (~700 chars TTS/min, ~1,500 LLM input + 200 output tokens/min):

| Stack Option | GPU / Infra Cost / min | STT / LLM / TTS APIs / min | Meet Bot Cost / min | **Total Cost / min (Own App)** | **Total Cost / min (Google Meet)** |
|---|---|---|---|---|---|
| **Commercial Benchmark (Tavus CVI + Recall.ai)** | Included in Tavus | `$0.32–$0.59` (Tavus blended) | `$0.0083` (`$0.50/hr` Recall) | **`$0.32–$0.59/min`** | **`$0.33–$0.60/min`** |
| **Recommended Hybrid (1× 4090 Community + OSS TTS + Deepgram Flux + Gemini 2.5 Flash + Attendee)** | `$0.0033` (2 calls) / `$0.0065` (1 call) | `$0.0065` (Flux) + `$0.001` (Gemini Flash) + `$0.00` (Chatterbox/CosyVoice) | `$0.004` (Attendee CPU VM) | **`~$0.011–$0.014/min`** | **`~$0.015–$0.018/min`** |
| **Hybrid Low-Ops (1× 4090 Secure + ElevenLabs Flash v4 + Deepgram Flux + Recall.ai)** | `$0.0074` (2 calls) / `$0.0148` (1 call) | `$0.0065` (Flux) + `$0.001` (Gemini) + `$0.028` (700 chars @ `$0.04/1k`) | `$0.0083` (Recall) / `$0.0042` (Startup) | **`~$0.043–$0.050/min`** | **`~$0.047–$0.058/min`** |
| **100% Open-Source Zero-API (1× L40S Community + Kyutai/Parakeet + vLLM + CosyVoice + FlashHead + Attendee)** | `$0.0050` (2 calls) / `$0.0100` (1 call) | **`$0.00`** (all self-hosted) | `$0.004` (Attendee CPU VM) | **`~$0.005–$0.010/min`** | **`~$0.009–$0.014/min`** |

*(Note: GPU hourly rates apply whenever the GPU pod is running. For bursty prototype demos, use RunPod auto-stop / serverless or spin down pods when idle to avoid idle GPU burn.)*

---

## 5. System Architecture & Data-Flow Blueprint

### 5.1 Offline Digital Twin Factory (Runs Once per Twin in ~5–30 Mins)

```
[1–2 Min Consent Video (1080p, 25/30fps) + Clean Audio (48kHz WAV)]
   |--(0–15s Spoken Consent Statement)--> [Consent Hash & Audit Log]
   |--(15–75s Varied Expressive Speech)--> [Denoise + Slice 24kHz] --> [Voice Profile: Chatterbox/CosyVoice Ref OR GPT-SoVITS 1-min Fine-Tune]
   |                                  --> [Face Align + Crop 256x256] --> [MuseTalk 1.5 Identity Fine-Tune (or Keyframe Ref for SoulX-FlashHead)]
   |--(75–120s Natural Silent Listening/Nodding/Blinking)--> [Mood-Tagged Seamless Idle Video Clips (Neutral / Warm / Attentive)]
```

### 5.2 Online Real-Time Runtime Loop (LiveKit Agents + GPU Worker + Dual Channels)

```mermaid
flowchart LR
    UserApp["Own Web/Mobile App (WebRTC)"] <-->|"Opus + 720p30"| LK["LiveKit SFU Server (Apache 2.0)"]
    Meet["Google Meet / Zoom / Teams"] <-->|"Chrome Bot (Xvfb)"| Bot["Attendee (MIT) or Recall.ai"]
    Bot <-->|"LiveKit Room Bridge"| LK
    LK <-->|"Ingress Audio + Video"| Agent["LiveKit Agent Orchestrator (Python)"]
    Agent -->|"30ms Frames"| VAD["Silero VAD + Smart Turn v3 / Adaptive Interruption"]
    Agent -->|"16kHz Stream"| STT["Deepgram Flux (or Kyutai STT 1B)"]
    Agent -->|"Audio + Sampled Frame"| Perc["MediaPipe + SenseVoice Emotion State"]
    STT -->|"Final / Eager EOT"| Brain["Prompt Builder + Mem0 Recall (<350ms Timeout)"]
    Perc --> Brain
    Brain -->|"Streaming Tokens + Tags"| LLM["Gemini 2.5 Flash / GPT-4.1-mini (or vLLM)"]
    LLM -->|"Sentence Chunks + [laugh]"| TTS["Chatterbox-Turbo / CosyVoice 3 (or ElevenLabs v4)"]
    TTS -->|"24kHz PCM + Word Timestamps"| Avatar["GPU Avatar Worker: MuseTalk 1.5 / SoulX-FlashHead"]
    VAD -.->|"Real Barge-In -> Cancel Task + Flush Playout (<200ms)"| Avatar
    Avatar -->|"Synced Video 30fps + Audio Track"| LK
```

---

## 6. 6-Week Implementation Roadmap (Prototype to Production-Ready Demo)

| Phase | Timeline | Objectives & Deliverables | Exit Criteria / Measurable Gate |
|---|---|---|---|
| **Phase 0: Twin Capture & Asset Factory** | **Days 1–3** | Provision 1× RTX 4090 (or L40S) Linux server; build 2-min recording script & FFmpeg preprocessing pipeline; verify voice cloning (`Chatterbox-Turbo` + `GPT-SoVITS`) and test both avatar paths (`MuseTalk 1.5` fine-tune on real video loop vs `SoulX-FlashHead Model_Lite`). | Clean 1080p twin kit recorded; subjective voice & face likeness approved; both avatar pipelines hit `>=25 FPS` on single GPU. |
| **Phase 1: Low-Latency Voice Core** | **Week 1** | Deploy self-hosted `LiveKit Server` + `coturn` + `LiveKit Agents`; integrate `Silero VAD` + `Deepgram Flux` (or `Smart Turn v3`) + `Gemini 2.5 Flash` + `Chatterbox-Turbo`/`CosyVoice 3`; engineer emotion-tag + naturalness prompt rules (capped disfluencies, 5–15 word turns). | End-to-end audio latency `<900 ms` in Own Web App; interrupts cleanly on real speech (`<200 ms` flush) while **ignoring `"mm-hmm"` / `"yeah"` backchannels (`>=85%` pass rate)**. |
| **Phase 2: Live Video Avatar Bridge** | **Week 2** | Wrap chosen avatar engine (`MuseTalk 1.5` + listening-loop state machine OR `SoulX-FlashHead Model_Lite`) as a `LiveKit` custom `VideoSource` + `AudioSource` publisher synced frame-by-frame to TTS PCM; implement dual Speaking/Listening switching & barge-in frame buffer flush. | Zero lip-sync drift over 15-min continuous call; smooth listening nods/blinks while user speaks; ear-to-ear audio+video latency **`<1,300 ms`** in Own Web App. |
| **Phase 3: Emotion Perception & Cross-Call Memory** | **Week 3** | Add `MediaPipe` facial blendshapes (client-side or server-sampled) + `SenseVoice-Small` vocal emotion state injection; integrate self-hosted `Mem0` + `Qdrant` pre-turn recall (`<350 ms` hard timeout) and post-turn async memory extraction; truncate LLM chat history at exact interrupted word timestamp. | Agent adapts tone empathetically to user frustration/excitement; remembers facts from Call #1 in Call #2 with `0 ms` extra tool-call pause. |
| **Phase 4: Google Meet / Zoom / Teams Integration** | **Week 4** | Deploy self-hosted `Attendee` (MIT) Docker stack; wire `LiveKit` room stream directly into Chrome bot's `getUserMedia` / webpage streamer; configure signed-in Google Workspace SAML bot account (lobby skip); add **group-call wake-word / addressed-to-me gate**; integrate `Recall.ai` toggle for enterprise edge rooms; add AI disclosure intro + watermark. | Bot reliably joins Google Meet & Zoom, renders 720p avatar camera tile cleanly, speaks only when addressed in multi-party calls, and handles host admit/kick gracefully. |
| **Phase 5: Concurrency, Listener-Side Benchmarks & Polish** | **Weeks 5–6** | Optimize VRAM (`torch.compile`, FP16/FP8, shared TTS pool); run automated acoustic probe benchmarks to measure **true listener-side latency** (catching framework understatement); load-test **3 concurrent calls** on 1× GPU; add Own Web/Mobile UI polish + admin Twin Onboarding Portal. | **3 concurrent calls stable** on 1× GPU (`<1.5s` Own App, `<2.2s` Meet); automated regression test passes 20 backchannel + barge-in + memory test cases. |

---

## 7. Step-by-Step Build Instructions (Fast-Start Single-GPU Guide)

### Step 1: Provision Hardware & Base Stack
1. **Rent 1× GPU Node** (Ubuntu 22.04/24.04, CUDA 12.4+, Python 3.11+, 100 GB NVMe):
   - **Hybrid Recommendation:** `1× RTX 4090 (24 GB VRAM)` + `8–16 vCPU` + `32–64 GB RAM` (e.g., RunPod Community `~$0.39/hr` or Secure `~$0.89/hr`).
   - **All-Open-Source Recommendation:** `1× L40S (48 GB VRAM)` + `16 vCPU` + `64 GB RAM` (`~$0.44–$0.79/hr` Community).
2. **Install Core System Dependencies:**
   ```bash
   sudo apt-get update && sudo apt-get install -y ffmpeg git git-lfs pulseaudio xvfb libsndfile1
   pip install uv
   ```
3. **Deploy Self-Hosted LiveKit Server + Coturn (Docker Compose):**
   - Run `livekit/livekit-server` (Apache 2.0) on ports `7880` (WS/HTTP), `7881` (RTC TCP), and `50000–50100/udp` (WebRTC media), fronted by TLS (Caddy/Nginx) and `coturn` (BSD-3) on `3478`/`5349` for strict corporate firewalls.

### Step 2: Capture & Preprocess the 2-Minute Digital Twin Consent Kit
Have the human subject sit in steady soft front lighting, webcam/camera at eye level (`1080p, 25 or 30 fps`, quiet room, lavalier/condenser mic at `48 kHz`), looking straight into the lens:
1. **`0:00–0:15` Consent Statement:** *"I, [Full Name], consent to the creation and real-time conversational use of a digital twin replica of my voice and likeness."* (Saved permanently with timestamp/IP hash).
2. **`0:15–1:15` Expressive Speech Segment:** Read 4 short natural paragraphs covering **warm/friendly**, **focused/analytical**, **curious/surprised**, and **empathetic/calm** delivery, keeping head shoulders-up and avoiding hand-over-mouth occlusion.
3. **`1:15–2:00` Natural Attentive Listening Segment:** Look calmly at the lens without speaking for 45 seconds — blink naturally, breathe, give 3–4 gentle subtle nods and small warm half-smiles.
4. **Normalize Assets with FFmpeg:**
   ```bash
   # Convert video to clean constant 25 fps H.264 for MuseTalk / Face Extraction
   ffmpeg -i raw_twin.mp4 -r 25 -c:v libx264 -pix_fmt yuv420p -an twin_25fps.mp4
   # Extract speech segment audio as clean 24 kHz mono WAV for TTS cloning / fine-tuning
   ffmpeg -i raw_twin.mp4 -ss 00:00:15 -to 00:01:15 -ac 1 -ar 24000 twin_voice_24k.wav
   # Slice listening segment into seamless loop clip (ping-ponged or cross-faded)
   ffmpeg -i twin_25fps.mp4 -ss 00:01:15 -to 00:02:00 -c copy twin_listen_loop.mp4
   ```

### Step 3: Build Twin Models (Fast-Start Path A via OpenAvatarChat vs. Custom LiveKit Path B)
- **Fastest Solo Demo (Under 1 Hour to Working Web Call via `OpenAvatarChat`):**
  Verified install flow from `HumanAIGC-Engineering/OpenAvatarChat` (Apache 2.0):
  ```bash
  git clone https://github.com/HumanAIGC-Engineering/OpenAvatarChat.git
  cd OpenAvatarChat
  git submodule update --init --recursive --depth 1
  uv run install.py --config config/chat_with_openai_compatible_bailian_cosyvoice.yaml
  uv run scripts/download_models.py --handler flashhead
  python app.py --config config/your_chosen_config.yaml
  ```
  - Swap the reference portrait image (`portrait.png`) to the sharpest neutral frame of `twin_25fps.mp4` for `SoulX-FlashHead` (`Model_Lite`), or point `MuseTalk` to `twin_25fps.mp4` (using `twin_listen_loop.mp4` for idle/listening), and supply `twin_voice_24k.wav` to `CosyVoice` / `Chatterbox-Turbo`.
- **Production-Ready Custom Path (LiveKit Agents + Twin Fine-Tuning — Needed for Meet/Zoom + Mobile SDK):**
  1. **Fine-Tune MuseTalk 1.5 (`TMElyralab/MuseTalk`, MIT):** Follow the repo's preprocessing (face align to `256×256`, Whisper audio embedding extraction) on `twin_25fps.mp4` (`0:15–1:15`) and run Stage 2 fine-tuning so teeth/jaw identity locks tightly to that specific person. Store the resulting identity checkpoint + `twin_listen_loop.mp4` frames in RAM/VRAM cache.
  2. **Prepare Cloned Voice:**
     - *Fastest zero-shot + tags:* Pre-cache the speaker embedding from `twin_voice_24k.wav` inside a persistent FastAPI/gRPC `Chatterbox-Turbo` (MIT) or `CosyVoice 3` (Apache 2.0) worker.
     - *Maximum 1-min vocal clone:* Run `GPT-SoVITS` (MIT) 1-minute fine-tune on sliced 5–10s segments of `twin_voice_24k.wav` and expose a streaming sentence-chunked endpoint.

### Step 4: Implement the LiveKit Real-Time Agent & Synced A/V Publisher
Create a Python `livekit-agents` worker (`agent_worker.py`) structured around these exact engineering rules (derived from `arXiv:2611.19118`, `arXiv:2610.11015`, `arXiv:2610.12802`, and Pipecat/LiveKit patterns):

1. **Audio Ingress & Backchannel-Safe Turn Control:**
   - Wire `Silero VAD` (MIT) -> `Deepgram Flux` (`EagerEndOfTurn` at `0.4`, `EndOfTurn` at `0.7`) OR `LiveKit Adaptive Interruption Handling` + `Smart Turn v3` (BSD-2).
   - **Mandatory Rule:** Never stop agent output on `<350 ms` single-word backchannels (`"mm-hmm"`, `"yeah"`, `"uh-huh"`, `"ok"`) during an active sentence unless `min_interruption_words >= 2` or sustained vocal overlap `>400 ms` occurs!
2. **Parallel Perception & Non-Blocking Memory Hook:**
   - Run `Mem0` vector lookup asynchronously as soon as the partial transcript stabilizes, capped by a **strict `350 ms` `asyncio.wait_for` timeout**. If `Mem0` misses the timeout, answer immediately without blocking!
   - Maintain a lightweight state string updated every turn from `SenseVoice-Small` (audio emotion) + `MediaPipe` blendshapes (`user_emotion="engaged / slightly hurried"`).
3. **LLM System Prompt Rules for Human Naturalness:**
   - Force **short spoken turns (1–3 sentences, 8–25 words)** suitable for live speech.
   - Instruct selective emotion/paralinguistic markup matching your TTS engine (`[chuckle]`, `[sigh]` for Chatterbox; `<laugh>` for Orpheus; `<emotion value="warm"/>` for Cartesia).
   - Enforce the **`arXiv:2610.11015` Anti-Front-Loading Guardrail:** *"Do NOT start replies with 'Um' or 'Uh'. Use at most one natural mid-sentence pause or brief word like 'actually' or 'well' every 2–3 turns when genuinely thinking."*
   - **Context Truncation on Barge-In:** Track TTS word-level playback timestamps; when interrupted, trim the assistant's committed message in chat history to **only the words actually played out loud** before the barge-in.
4. **Synchronized Audio + Video Track Publishing (`rtc.AudioSource` + `rtc.VideoSource`):**
   - **Never send TTS audio to LiveKit directly and video on a separate unclocked timer** — they will drift!
   - Instead, pipe each 24 kHz TTS PCM chunk into your GPU Avatar Worker (`MuseTalk 1.5` or `SoulX-FlashHead`), which yields `(video_frame_i420, matching_20ms_audio_frames)` locked to a shared monotonic presentation clock (`25` or `30 fps`, e.g., `40 ms` or `33.3 ms` per frame).
   - When `state == LISTENING` (queue empty), the publisher yields frames smoothly from `twin_listen_loop.mp4` (or `SoulX-FlashHead` idle/listening conditioned on user audio) with silent/comfort audio frames.
   - When a **real barge-in** triggers, immediately set `cancel_event`, flush both the TTS queue and the avatar frame buffer within **`<200 ms`**, and transition cleanly back to listening frames via 2–3 frame cross-dissolve.

### Step 5: Build the Own Web & Mobile App Client
- **Web App (`Next.js` / React):** Use `@livekit/components-react` (`LiveKitRoom`, `VideoTrack`, `AudioTrack`, `useLocalParticipant`) to render the twin's 720p/1080p stream full-screen with `<100 ms` WebRTC jitter config. Add an opt-in **Client-Side MediaPipe FaceLandmarker (`@mediapipe/tasks-vision`)** sending lightweight JSON blendshape summaries (`smile`, `browDown`, `eyeLookAway`) over a LiveKit DataChannel every 500 ms — **zero raw user video leaves the browser if privacy mode is enabled!**
- **Mobile App (React Native / Flutter / Swift):** Use the official `livekit-react-native` or `livekit-client-sdk` (Apache 2.0) — exact same LiveKit room token endpoint!

### Step 6: Connect Google Meet, Zoom & Microsoft Teams (`Attendee` + Optional `Recall.ai`)
1. **Self-Hosted Bot Deployment (`attendee-labs/attendee`, MIT):**
   - Deploy Attendee via Docker on a CPU node (`4+ vCPU, 8 GB RAM` per 1–2 concurrent bots).
   - Verify the Google Meet browser launch parameters observed in Attendee's codebase (`web_bot_adapter.py`) and Vexa's CPU optimization (`--in-process-gpu` prevents ~357% software WebGL CPU burn, cutting per-bot CPU from ~4.4 cores to ~1.15 cores!):
     - Headful Chrome inside `Xvfb :99 -screen 0 1280x720x24`
     - Flags: `--use-fake-device-for-media-stream`, `--use-fake-ui-for-media-stream`, `--autoplay-policy=no-user-gesture-required`, `--disable-blink-features=AutomationControlled`, `--in-process-gpu`.
   - Point Attendee's `voice_agent_settings.url` at a lightweight **minimal HTTPS webpage** hosted on your own server that joins the exact same **LiveKit Room** (displaying the avatar `<video>` fullscreen at `1280×720` and playing the LiveKit `AudioTrack`, while passing `getUserMedia({ audio: true })` back into LiveKit!). Note: Attendee captures `ximagesrc` at `15 fps` + `alsasrc` mono `16 kHz` via GStreamer -> `aiortc`.
2. **Skip the Lobby (Signed-In Bot Identity):**
   - Provision a dedicated Google Workspace account (e.g., `twin-name@yourdomain.com`) with SAML SSO configured per Attendee's `signed_in_bots.md` guide. Invite that email to Google Meet calendar events so it **skips the waiting room** and displays a verified name and portrait rather than an anonymous badge.
3. **Multi-Party Group Call Turn Gate (Crucial for Meet/Zoom!):**
   - In 1:1 calls, the AI replies to every user turn. In a **5-person Google Meet**, replying after every human speaks ruins the meeting!
   - Add a **Group-Call Address Classifier** right after STT `EndOfTurn`: only trigger a spoken reply if:
     - The transcript contains the AI's wake name (`"Artie"`, `"Hey Alex"`, etc.), **OR**
     - A lightweight zero-shot prompt check (`<100 ms` on Gemini Flash / 8B) scores `is_addressed_to_ai == true` given the last 3 turns, **OR**
     - It is a 1:1 meeting (`participant_count == 2`).
   - Otherwise, silently log the transcript into `Mem0` working context and keep streaming the attentive listening video!
4. **Recall.ai Instant Fallback:** For enterprise Zoom/Teams meetings with strict anti-bot rules where Attendee struggles, swap only the bot creation webhook to **Recall.ai** (`POST /api/v1/bot/` with `google_meet: "web_4_core"` and `output_media.camera.kind: "livekit"`). Your LiveKit agent code stays **100% identical**.

---

## 8. Risks, Compliance Guardrails & Verification Checklist

### 8.1 Legal & Platform Risks (2026 Landscape)
1. **EU AI Act Article 50 (In Force 2 August 2026; Art. 50(2) Marking Dec 2026):**
   - **Art. 50(1):** Users **must be clearly informed** they are speaking with an AI (open every call with an explicit spoken + UI/Meet-chat disclosure, e.g., *"Hi, I'm [Name]'s AI twin..."*, plus display-name suffix like `[AI]`).
   - **Art. 50(4):** Photorealistic deepfake likenesses require clear disclosure; embed invisible per-frame watermarks or metadata.
   - **Workplace Emotion Recognition Ban:** Under EU AI Act rules (explicitly flagged in Tavus's own perception docs), **disable biometric emotion inference in EU workplace/education calls** — rely on expressive *output* (warm/natural prosody and facial motion matching your own words) rather than inferring employees' emotions.
2. **Biometric Consent & Recording Laws:** Store the 15s spoken consent video + cryptographic hash before generating any Digital Twin; in multi-party Meet calls, comply with two-party/all-party recording consent laws before enabling audio transcription/recording.
3. **Google Meet Operational Limits:** Respect `~30–50` concurrent logins per Google Workspace bot account; expect Workspace admins in strict orgs to block uninvited external bots or click Remove.

### 8.2 Pre-Demo Validation Checklist (Measure Like `arXiv:2611.19118`)
- [ ] **External Ear-to-Ear Probe Test:** Record microphone playback from a second client device (not server logs!) across 20 prompts; verify **median `<1,250 ms` (Own App)** and **`<2,000 ms` (Google Meet)**.
- [ ] **Backchannel Stress Test:** Play `"mm-hmm"`, `"yeah"`, `"right"`, `"ok"` mid-sentence 20 times; verify the avatar **keeps speaking cleanly on `>=17/20` trials** (fixing the default `26/28` failure!).
- [ ] **Barge-In Flush Test:** Interrupt mid-sentence with a full phrase (`"Wait, hold on, change that to Tuesday"`); verify audio+video halt within **`<250 ms`** and chat context records **only the spoken prefix**.
- [ ] **15-Minute Thermal & VRAM Soak Test (3 Concurrent Calls):** Confirm zero OOMs, zero A/V lip-sync drift, and stable `>=25 FPS` across 3 simultaneous streams on 1× GPU.
- [ ] **Cross-Call Memory Recall Test:** Share 3 specific facts in Call #1; verify recall in Call #2 within the first turn with **`0 ms` tool-call pause**.
