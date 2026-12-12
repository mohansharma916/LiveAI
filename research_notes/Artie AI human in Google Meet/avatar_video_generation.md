# Real-time photorealistic AI human video avatars for live calls: how the video side works (as of 3 Dec 2026)

Notes on sources: most commercial figures are vendor claims or come from comparison pages written by a competing vendor (Anam, Beyond Presence, LemonSlice). The figures measure different things: render-only latency, time-to-first-frame (TTFF) at connect, and end-of-user-speech-to-reply. Each is labelled below. Dates are 2026 unless stated otherwise.

## 1. Which avatar technology does Artie use?

### Takeaway
No public evidence names Artie's video or avatar vendor. Artie (artie.ai, made by Artisan AI, launched 1 Dec 2026) is confirmed to join Google Meet and Zoom calls. Its own pages never say that it shows a rendered human face, has emotions, or which rendering stack it uses.

### Cited Findings
- Artie is made by Artisan AI, Inc. ("© 2026 Artisan AI, Inc."). The site claims "$35 million raised" and shows a Y Combinator logo. It names no avatar, voice or video vendor. The only companies it names are integrated apps (Slack, Salesforce, GitHub, Zoom, Google Meet). — [artie.ai](https://artie.ai/)
- Meeting feature: "Invite an AI employee to Zoom or Google Meet to talk through the work." The page also lists a separate "Digital twin" product, "An AI version of you that learns your preferences…", without saying how the twin is generated. — [artie.ai](https://artie.ai/)
- The Artie "Chief of Staff" page has the heading "Meet face to face: Add his email address to your Google Meet invite." The image filename includes "video-call". The page does not mention an avatar, a realistic face, emotions or a camera. — [artie.ai/employees/artie](https://artie.ai/employees/artie)
- Founder announcement (Jaspar Carmichael-Jack): "Autonomous colleagues (not assistants) with company emails, phones and computers who work in Slack and join Zoom calls." — [X post](https://x.com/jasparcjack/status/2127801987513323716)
- The launch video was posted 1 Dec 2026. In it, people on a call debate whether Artie is human ("Did she tell you Artie is AI?" / "No, Artie's a human."). The write-up describes "a seat in video calls" but names no vendor. — [launchvideo.com](https://www.launchvideo.com/directory/artie)
- A third-party directory says that on calls the agent can speak via audio, share its screen and talk with participants. — [There's An AI For That](https://theresanaiforthat.com/ai/artie/) (search-result summary; the reviewer said they had not tested the meeting features hands-on)
- Name collision: an older Artie (AR avatar startup, 2018) and the artie.com data-pipeline company are unrelated. — [TechCrunch 2018](https://techcrunch.com/2018/12/06/artie-aims-to-bring-you-closer-to-your-digital-idols-with-autonomous-ar-avatars/?_guc_consent_skip=1587743615)

### Inferences
- If Artie does show a live photoreal face in Meet, it most likely comes from a third-party real-time avatar API (Tavus, Anam, HeyGen LiveAvatar, Simli, Beyond Presence, Hedra, LemonSlice, etc.). That stream would be piped into the meeting through a meeting-bot layer that can drive a bot's camera, such as Recall.ai Output Media (see Q6). This pattern is well documented, but it is an inference and is not confirmed for Artie.
- The confirmed facts (joins by email invite, speaks, shares screen, has a phone number) fit an audio-plus-screen-share agent just as well as one with a face. "Meet face to face" is marketing copy, not proof of a rendered face.

### Gaps
- No job posts, engineering blog, demo artefacts, vendor case study or partner listing were found that tie Artie to any avatar vendor.
- I could not watch the launch video frames, so I cannot confirm whether a synthetic face appears on camera.

## 2. Commercial real-time avatar APIs: architecture, latency, fps/resolution, emotion control, pricing, integrations

### Takeaway
The 2026 vendors use two main architectures:
- **3D Gaussian splatting (3DGS) heads with a neural or diffusion refinement pass:** Tavus Phoenix-4, Simli Trinity.
- **Two-stage "audio-to-motion diffusion/flow transformer + fast neural renderer":** Anam Cara-3/4 and Tavus Phoenix-4.5 (GAN renderer). LemonSlice is described as a diffusion transformer.

Render latency claims are about 70–150 ms. End-of-speech-to-reply is about 1.2–2.7 s in the only cross-vendor benchmarks, which a vendor ran. Emotion control is explicit only at Tavus (Phoenix-4+) and Anam (Cara-4 "Director Notes" LLM tags).

### Cited Findings

**Tavus (Conversational Video Interface: Phoenix rendering, Raven perception, Sparrow turn-taking)**
- Phoenix-4 was launched 18 Feb 2026 as a "real-time human rendering model with emotional intelligence". — [BusinessWire release (title)](https://www.businesswire.com/news/home/20260218278213/en/Tavus-Launches-Phoenix-4-the-First-Real-Time-Human-Rendering-Model-with-Emotional-Intelligence); [Tavus on X](https://x.com/tavus/status/2024163626765148488)
- Phoenix-4 claims (from coverage, via search-result summary):
  - "Gaussian-diffusion model" with sub-600 ms latency, 1080p at 40 fps.
  - 10+ emotion states (happiness, sadness, anger, surprise, disgust, fear, excitement, curiosity, contentment), steerable "through prompts" or left autonomous.
  - [MarkTechPost, 18 Feb 2026](https://www.marktechpost.com/2026/02/18/tavus-launches-phoenix-4-a-gaussian-diffusion-model-bringing-real-time-emotional-intelligence-and-sub-600ms-latency-to-generative-video-ai/) (page returned 403, so the claims come from the search summary)
- Tavus docs describe Phoenix as "a Gaussian diffusion model" that generates "full-face expressions and micro-movements in real time". Expressions adjust "based on context, tone, and conversational cues". — [Tavus docs: Models](https://docs.tavus.io/sections/models)
- Phoenix-4 is "3D Gaussian splatting plus a neural clean-up pass". It generates roughly a 512×512 px region around the face, composited onto recorded body footage. Emotion is controllable and adjustable in real time, with active listening in the face and controllable head pose. — [Tavus blog: Phoenix-4.5, 10 Sep 2026](https://www.tavus.io/blog/phoenix-4-5)
- Phoenix-4.5 (10 Sep 2026) changes the design. There are now two models:
  - a streaming diffusion transformer "animator", distilled to "a couple of sampling steps";
  - a GAN-based half-body renderer.
  - It renders the full frame (face, head, neck, shoulders, torso, background) in one pass with no mask or seam.
  - Speed: 134 ms audio-to-video (elsewhere "under 130 ms"); about 35–40 fps end-to-end "on slower machines".
  - Head motion ΔP is 0.464 → 0.605. Lip-sync AVSR is 0.261 → 0.304 (about +16%).
  - Human-preference Elo: fine-tuned Phoenix-4 929; zero-shot Phoenix-4.5 1002; fine-tuned Phoenix-4.5 1069.
  - [Tavus blog: Phoenix-4.5](https://www.tavus.io/blog/phoenix-4-5)
- Raven (perception) reads camera, audio and screen share. It interprets emotion and intent from visual cues and vocal tone. Raven-2 adds visual history and screen awareness, and "callouts" can trigger functions. — [Tavus docs: Models](https://docs.tavus.io/sections/models)
- Sparrow (turn-taking) is "transformer-based" and decides when to listen, wait or speak, handling backchannels and interruptions. — [Tavus docs: Models](https://docs.tavus.io/sections/models). Sparrow-1 has a 55 ms median floor-prediction. — [Cody comparison, 28 Aug 2026](https://meetcody.ai/blog/real-time-ai-avatar-models-compared/)
- Tavus timeline:
  - Phoenix-3 retires 14 Dec 2026.
  - "Griffin", a full-duplex video-to-video model, has been in preview since Oct 2026.
  - A per-frame invisible watermark and a Content Verification API arrived 25 Nov 2026.
  - Tavus is "full-duplex" and works with LiveKit and Pipecat.
  - [Fora Soft, checked 26 Nov 2026](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call)
- Tavus pricing: $0.32/min blended (Growth), $0.59/min (Starter). This includes perception, LLM, TTS and WebRTC. Transport is WebRTC over Daily. — [Cody, Aug 2026](https://meetcody.ai/blog/real-time-ai-avatar-models-compared/)

**Anam (Cara-3, Cara-4, Cara-4.1 Express)**
- Cara-3 is two-stage:
  - A diffusion transformer maps audio to motion embeddings (head position, eye gaze, lip shape, facial expression). It uses a custom flow-matching variant, because off-the-shelf versions "were not stable enough".
  - A separate renderer applies the motion to a reference image.
  - About 70 ms TTFF with both models run in sequence on an NVIDIA H200. The models are parameter-efficient, so many sessions fit on one GPU.
  - Any face can be animated from a single image without retraining.
  - [Anam blog: Cara-3](https://anam.ai/blog/cara-3-interactive-avatars)
- Cara-4: about 150 ms server-side generation and a sub-1 s median end-of-speech-to-first-response. Output is 25 fps at 1152×768 (landscape) or 768×1152 (portrait). Blended price is $0.18–0.24/min. — [Cody, Aug 2026](https://meetcody.ai/blog/real-time-ai-avatar-models-compared/)
- Anam Starter plan (Oct 2026): $12/month for 50 min, then $0.16/min. Integrations: LiveKit, Pipecat, ElevenLabs, Vapi. — [Fora Soft](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call)
- Anam's own benchmark (16 Oct 2026) measured end-of-user-speech → reply start and Start → first frame (connect):

  | Vendor | Reply (median) | Connect |
  |---|---|---|
  | Anam | 1.24 s | 1.42 s |
  | HeyGen | 1.82 s | 3.66 s |
  | Tavus | 1.86 s | 5.00 s |
  | LemonSlice | 2.10 s | 9.72 s |

  Anam ran this study, so it is vendor-run. — [Anam compare](https://anam.ai/compare)
- On a shared LiveKit pipeline, full-reply medians were: Anam 2.12 s, Synthesia 2.20 s, Tavus 2.46 s, HeyGen 2.58 s, LemonSlice 2.70 s. — [Fora Soft](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call)

**HeyGen (Interactive Avatar → LiveAvatar)**
- HeyGen's Interactive Avatar shut down 31 Mar 2026 and was replaced by LiveAvatar. LiveAvatar uses session tokens and command events (e.g. `avatar.interrupt`) and ships as a LiveKit plugin. — [Fora Soft](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call)
- LiveAvatar architecture is described only as "proprietary". The ~471 ms TTFB figure is marked "disputed". Price is $0.095/min (Lite) to $0.25/min (Full). Emotion control is "not offered", and reviewers call its emotional register "flat". It supports LiveKit, Pipecat and TEN. — [Cody, Aug 2026](https://meetcody.ai/blog/real-time-ai-avatar-models-compared/)
- HeyGen claims "<300 ms median time to first frame". This is a connection figure, not reply latency. — [search summary of LemonSlice / Beyond Presence comparison pages](https://lemonslice.com/i/best-avatar-api)

**Simli (Trinity)**
- Gaussian-splatting based, with "under 300 ms" latency. Price is $0.009/min for rendering only. Supports LiveKit and Pipecat. Reviewers flag its idle behaviour. — [Cody](https://meetcody.ai/blog/real-time-ai-avatar-models-compared/); [Fora Soft](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call)
- A Recall.ai tutorial uses Simli as the animated avatar inside a Pipecat + OpenAI Realtime meeting bot. — [Recall.ai blog](https://www.recall.ai/blog/how-to-build-an-open-source-meeting-agent) (search-result summary)

**Beyond Presence (Genesis)**
- Proprietary "Genesis" model. Claims under 100 ms streaming inference, ≤250 ms global avatar latency, and about 1.0–1.2 s reply end-to-end. Pricing: €0.087–0.175/min (speech-to-video) and €0.175–0.35/min (full agent). Supports LiveKit and Pipecat. — [Cody](https://meetcody.ai/blog/real-time-ai-avatar-models-compared/); [Beyond Presence comparison](https://www.beyondpresence.ai/blog/beyond-presence-vs-tavus-vs-heygen-vs-anam-2026)

**LemonSlice**
- Diffusion transformer, 471 ms self-reported. About $0.21/min. WebRTC over Daily. Reviewers praise its gesture and hand movement. — [Cody](https://meetcody.ai/blog/real-time-ai-avatar-models-compared/)

**D-ID (Agents)**
- Proprietary. Claims "low latency" with no figure, and was rated slow in independent testing. About $0.35/min. WebRTC over Janus, no SDK. — [Cody](https://meetcody.ai/blog/real-time-ai-avatar-models-compared/)

**bitHuman**
- SDK released Aug 2025. Runs on ordinary CPUs (x86_64 and arm64) with no GPU. — [Fora Soft](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call)
- About $0.01/min self-hosted and about $0.04/min cloud. WebRTC over LiveKit. — [Cody](https://meetcody.ai/blog/real-time-ai-avatar-models-compared/)

**Hedra (Character-3 / Live Avatars)**
- Live Avatars launched 22 Jul 2025 in partnership with LiveKit. Claims "sub-100 ms latency", priced at $0.05/min, and works with any LLM or TTS via LiveKit Agents. — [AIBase](https://news.aibase.com/news/19893); [defi-daily](https://defi-daily.com/hedra-launches-live-avatars-with-livekit-delivering-real-time-ai-characters-at-ultra-low-latency-and-cost/)
- Conflict: one profile lists about 500 ms TTFF, a 10-minute session cap and US-only hosting. — [aiagents.wiki](https://aiagents.wiki/agents/hedra) (search-result summary; not verified)

**Synthesia (Interactive Avatar API)**
- Opened to Enterprise customers 15 Jul 2026, with a hosted version from 1 Oct 2026. You bring your own LLM and STT; turn-taking and interruptions are built in. Ships as a LiveKit plugin. Enterprise contract pricing. — [Fora Soft](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call)

**Newer 2026 entrants**
- Google Gemini Live Avatar went GA on 24 Sep 2026 with Gemini 3.8 Live. It produces lip-synced avatars with SynthID watermarks on audio and video. Custom avatars are allowlist-only, and latency is not published. — [Fora Soft](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call)
- Runway Characters launched 9 Mar 2026. It builds an avatar from one reference image on the GWM-1 world model. — [Fora Soft](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call). A Recall.ai example pairs a LiveKit agent with a Runway-generated avatar. — [LiveKit blog](https://livekit.com/blog/bring-livekit-agents-into-zoom-google-meet-and-microsoft-teams-with-recall-ai) (search-result summary)

**Integrations**
- No vendor page I read documents a native Zoom or Google Meet integration. Vendors ship WebRTC plus LiveKit, Pipecat or Daily, and meeting presence comes through a bot layer (see Q6). — [Fora Soft](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call); [Anam compare](https://anam.ai/compare)

### Inferences
- The industry has converged on separating **motion** from **appearance**. A small, fast, audio-conditioned generator (diffusion or flow transformer, distilled to 1–2 steps) produces a compact motion code. A cheap renderer then produces pixels: a GAN/warping network, 3DGS, or a lightweight neural renderer. This is why render latency is about 70–150 ms while full reply latency (STT + LLM + TTS + render + network) is about 1–2.5 s.
- Tavus moving from 3DGS (Phoenix-4) to a diffusion-animator + GAN renderer (Phoenix-4.5) suggests the Gaussian approach struggled with full-frame or upper-body generation and identity coverage. Tavus says 64% of identities that failed on Phoenix-4 now train.

### Gaps
- Not found with technical detail: Akool live avatar, Character.ai AvatarFX, Soul Machines (2026 status unclear), Hedra Character-3 architecture, D-ID architecture, Beyond Presence Genesis architecture, Simli Trinity internals.
- No independent (non-vendor) end-to-end latency benchmark was found.
- Output resolution and fps are unpublished for most vendors other than Tavus and Anam.

## 3. Underlying research: which audio-driven talking-head models run in real time, and on what GPU?

### Takeaway
Real-time-capable families:
- **Motion-latent + warping:** VASA-1, LivePortrait, Ditto, INFP-style.
- **Latent-inpainting lip sync:** MuseTalk.
- **Per-identity 3DGS heads:** GaussianTalker, TalkingGaussian. NeRF heads (ER-NeRF, RAD-NeRF) are slower.
- **Since late 2025, distilled streaming diffusion transformers:** REST, READ, SoulX-FlashTalk, StreamAvatar, TurboTalk.

Full-video diffusion models (EMO, Hallo, OmniHuman, Loopy) are offline. They have been made real time only by distillation, the same path Tavus took with Phoenix-4.5.

### Cited Findings
- **VASA-1** (Microsoft, NeurIPS 2024): generates 512×512 video online at up to 40 FPS with a 170 ms preceding latency, and 45 fps in offline batch mode, on a single RTX 4090. — [arXiv 2404.10667](https://arxiv.org/pdf/2404.10667); [project page](https://vasavatar.github.io/VASA-1/)
- **LivePortrait** (Kuaishou authors, 3 Jul 2024):
  - Uses an implicit-keypoint framework rather than diffusion, with stitching and retargeting MLPs.
  - The authors state that compact implicit keypoints "can effectively represent a kind of blendshapes".
  - Trained on about 69M frames. Runs at 12.8 ms per frame on an RTX 4090 with PyTorch.
  - [arXiv 2407.03168](https://arxiv.org/abs/2407.03168)
- **MuseTalk 1.5** (MIT licence, release 28 Mar 2025): real-time lip sync by inpainting a 256×256 face region in latent space, at 30+ fps on a Tesla V100. Often paired with LivePortrait. — [Fora Soft](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call)
- **Ditto** (ACM MM 2025):
  - An off-the-shelf motion extractor plus a diffusion transformer that generates in a specific motion space.
  - "Diverse conditional signals" control generation.
  - Designed for "streaming processing, real-time inference, and low first-frame delay". The abstract gives no fps or GPU figure.
  - [arXiv 2411.19509](https://arxiv.org/abs/2411.19509)
- **INFP** (5 Dec 2024):
  - A dyadic model. The agent "alternates between speaking and listening based on the input dyadic audio", with no explicit role switching.
  - Stage 1 projects conversational facial behaviour into a low-dimensional motion latent space. Stage 2 maps dyadic audio to motion latents by denoising.
  - Introduces the DyConv dataset. The abstract gives no fps or GPU figure.
  - [arXiv 2412.04037](https://arxiv.org/abs/2412.04037)
- **GaussianTalker** (24 Apr 2024): builds a canonical 3DGS head and deforms it in sync with audio. A spatial-audio attention module predicts per-Gaussian attribute offsets. Rendering speed is "up to 120 FPS"; the GPU is not stated in the abstract. — [arXiv 2404.16012](https://arxiv.org/abs/2404.16012)
- **GaussianEmoTalker** (2026, title only): "Real-Time Emotional Talking Head Synthesis with Audio-Driven and Blendshape-Based 3D Gaussian Splatting". — [arXiv 2607.00959](https://arxiv.org/pdf/2607.00959)
- **Streaming and distilled diffusion talking heads (late 2025 to 2026; titles and claims from arXiv listings):**
  - REST: real-time end-to-end streaming via ID-context caching and asynchronous streaming distillation. — [arXiv 2512.11229](https://arxiv.org/pdf/2512.11229)
  - READ: real-time asynchronous diffusion for audio-driven talking heads. — [arXiv 2508.03457](https://arxiv.org/pdf/2508.03457)
  - SoulX-FlashTalk: real-time infinite streaming via self-correcting bidirectional distillation. — [arXiv 2512.23379](https://arxiv.org/pdf/2512.23379)
  - SoulX-FlashHead: infinite real-time streaming talking heads. — [arXiv 2602.07449](https://arxiv.org/pdf/2602.07449)
  - StreamAvatar: streaming diffusion for real-time interactive avatars. — [arXiv 2512.22065](https://arxiv.org/pdf/2512.22065)
  - DyStream: streaming dyadic talking heads with flow-matching autoregression. — [arXiv 2512.24408](https://arxiv.org/pdf/2512.24408)
  - TurboTalk: progressive distillation to one-step generation. — [arXiv 2604.14580](https://arxiv.org/pdf/2604.14580)
  - DynaForcing: self-forcing distillation for streaming avatars. — [arXiv 2608.17707](https://arxiv.org/pdf/2608.17707)
  - Decoupled Self-Forcing Distillation: a two-stream causal pipeline. — [arXiv 2609.10317](https://arxiv.org/pdf/2609.10317)
- **NVIDIA Audio2Face** was open-sourced in Sep 2025 (models, SDK, training framework). It outputs 3D character facial animation, not photoreal video. — [Fora Soft](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call)

### Inferences
- Commercial stacks map closely onto this research:
  - Anam Cara-3 (audio → motion embedding via flow-matching DiT → renderer on a reference image) has the same shape as VASA-1, Ditto and INFP.
  - Tavus Phoenix-4.5's "streaming diffusion transformer distilled to a couple of steps" fits the 2025–26 distillation line (REST, SoulX-FlashTalk, TurboTalk).
  - Phoenix-4 and Simli Trinity correspond to the GaussianTalker / TalkingGaussian family.
- On GPUs: consumer RTX 4090-class GPUs suffice for one stream of the motion-latent models (VASA-1, LivePortrait). Vendors run batched sessions on datacenter GPUs (H100/H200, per Anam).

### Gaps
- Not verified this session, so no figures are cited: Wav2Lip, SadTalker, EMO, Hallo/Hallo2/Hallo3, EchoMimic, Loopy, OmniHuman, TalkingGaussian, GaussianAvatars, ER-NeRF, RAD-NeRF. My background understanding is that EMO, Hallo, Loopy and OmniHuman are offline diffusion models, far slower than real time, and that ER-NeRF and RAD-NeRF claim real-time rendering for person-specific models. Confirm these against the papers before using them.
- INFP's and Ditto's fps and GPU figures are in the full papers, not the abstracts, and were not retrieved.

## 4. How emotion, listening, head motion, blinking and idle behaviour are produced

### Takeaway
Four mechanisms are documented. In most systems, head motion, gaze and blinks are generated as part of the motion-latent sequence; nothing hand-animates them.

1. Expression inferred implicitly from TTS audio and prosody by the audio-to-motion model. This was Anam Cara-3's only source.
2. Explicit emotion conditioning (Tavus Phoenix-4/4.5 emotion states; Ditto-style conditional signals).
3. LLM-emitted inline emotion tags that the animator is conditioned on (Anam Cara-4 "Director Notes").
4. Dual-stream (dyadic) audio input, so the face also reacts while the *user* is speaking: listening and backchannel motion (Tavus Phoenix-4.5, INFP, DyStream).

### Cited Findings
- Phoenix-4.5's animator takes two audio streams: the PAL's (Tavus's term for its AI persona) own speech and the user's. It injects emotion, style and identity conditioning. Emotion follows "meaning and intonation of speech". Listening "carries through the face and upper body", and the head follows speech cadence. — [Tavus blog: Phoenix-4.5](https://www.tavus.io/blog/phoenix-4-5)
- Phoenix-4 supports controllable emotion adjustable in real time, active listening in the face, and controllable head pose. — [Tavus blog: Phoenix-4.5](https://www.tavus.io/blog/phoenix-4-5)
- Phoenix-4 claims 10+ emotion states, steerable via prompts or left to the model. — [MarkTechPost (via search summary)](https://www.marktechpost.com/2026/02/18/tavus-launches-phoenix-4-a-gaussian-diffusion-model-bringing-real-time-emotional-intelligence-and-sub-600ms-latency-to-generative-video-ai/)
- Tavus's docs say expressions adjust "based on context, tone, and conversational cues". Raven separately perceives user emotion from face and voice. — [Tavus docs: Models](https://docs.tavus.io/sections/models)
- The Phoenix-4.5 blog does not describe LLM tags as an emotion input, and it does not mention blinking. — [Tavus blog: Phoenix-4.5](https://www.tavus.io/blog/phoenix-4-5)
- Anam Cara-3 derives head position, eye gaze, lip shape and facial expression from the audio signal, with no separate emotion conditioning. Active listening, non-repetitive motion and graceful idle transitions are goals. Backchannels ("mm-hmm") are handled in the conversational layer, and better active listening is listed as future work. — [Anam blog: Cara-3](https://anam.ai/blog/cara-3-interactive-avatars)
- Anam Cara-4 "Director Notes": the LLM emits cues such as [laughter], [sad], [warm] interleaved with the speech, and the animation model is conditioned on them. — [HN Showcase](https://hnshowcase.com/post/48907348/real-time-avatars-that-change-emotions-as-you-talk) (search-result summary)
- Cara-4.1 Express: cues such as [curious] or [concerned] change delivery for part of a reply. An expressivity setting controls how strongly the avatar follows them, and speaking and listening styles can be instructed separately. — [Harry Smaje blog](https://smaje.net/blog/cara-4-1-express) (search-result summary)
- Anam also documents a separate perception loop that classifies the *user's* emotion, gaze and engagement from video to steer what the agent says and how. — [Anam blog: emotion-aware avatar](https://anam.ai/blog/interactive-avatar-emotion-context) (search-result summary)
- Research equivalents:
  - INFP maps dyadic audio to motion latents covering both speaking and listening states. — [arXiv 2412.04037](https://arxiv.org/abs/2412.04037)
  - LivePortrait's implicit keypoints act as blendshape-like controls. — [arXiv 2407.03168](https://arxiv.org/abs/2407.03168)
  - GaussianEmoTalker drives a 3DGS head with blendshapes for emotion. — [arXiv 2607.00959](https://arxiv.org/pdf/2607.00959)
  - DyStream handles dyadic streaming. — [arXiv 2512.24408](https://arxiv.org/pdf/2512.24408)
- HeyGen LiveAvatar offers no emotion control ("flat"). — [Cody](https://meetcody.ai/blog/real-time-ai-avatar-models-compared/). Simli is flagged for idle behaviour. — [Cody](https://meetcody.ai/blog/real-time-ai-avatar-models-compared/)

### Inferences
- A practical "emotional" pipeline has four parts:
  - **LLM:** chooses the words plus an emotion tag (or the system prompt sets a persona style).
  - **Expressive TTS:** renders prosody, possibly from the same tag (e.g. ElevenLabs v3/v4 audio tags; Anam has an ElevenLabs v4 integration post).
  - **Animator:** conditioned on TTS audio plus the tag, plus the user's audio for listening.
  - **Renderer:** produces the frames.
- When no user audio is fed in, the "listening" state is usually an idle-motion loop or a looped base video. Phoenix-4 composited the generated face onto recorded body footage. This is why older systems look frozen or repetitive while the user talks.
- Explicit FLAME/3DMM coefficients appear mainly in research systems and older pipelines. 2025–26 commercial systems describe learned motion embeddings rather than 3DMM parameters.

### Gaps
- No vendor documents how blinking is generated. It is presumably learned within the motion latent, but this is unconfirmed.
- I found no public detail on whether Tavus emotion is set by an API parameter, an LLM tag or automatic inference in production. Coverage only says "prompts" or autonomous.

## 5. How a digital twin / custom replica is created

### Takeaway
There are two regimes:
- **Per-identity fine-tuning:** Tavus records about 1–2.5 min of video with a spoken consent statement, then trains for hours. Phoenix-4 took about 4 h; Phoenix-4.5 takes about 2 h.
- **Zero-shot from a single image:** Anam Cara-3/4, Runway Characters, and the Phoenix-4.5 preview, which is ready in about 1 minute.

Zero-shot is possible because motion is learned identity-agnostically and the renderer only needs a reference appearance.

### Cited Findings
- Tavus training video, older guidance: at least 2 min, made of the consent script, then 1 min talking, then 1 min silence/listening. — [Tavus docs: Training your replica](https://docs.tavus.io/source-content/training-your-replica)
- Tavus training video, newer Phoenix-4 guidance: 30 s speaking + 30 s listening. — [Tavus docs: Replica training](https://docs.tavus.io/sections/replica/replica-training) (search-result summary)
- Tavus input specs:
  - 1080p minimum on one page, 720p on another.
  - 25+ fps, under 750 MB, MP4 (H.264/AAC) or WebM.
  - [Tavus docs: limitations and requirements](https://docs.tavus.io/source-content/limitations-and-requirements); [quality checklist](https://docs.tavus.io/sections/replicas/quality-checklist) (search-result summary; the pages conflict)
- Tavus consent: required only for personal replicas of real people. It is spoken at the start of the training video or sent as a separate consent video. Sample wording: "I, [full name], consent to the creation of a digital replica of my likeness for use with Tavus technology." — [Tavus docs: consent statement](https://docs.tavus.io/sections/troubleshooting/consent-statement)
- Phoenix-4 refinement takes about 4 h, and Phoenix-4.5 about 2 h. Phoenix-4.5 also offers a zero-shot preview from one image or video in about a minute. Full-body framing and moving backgrounds cause failures. — [Tavus blog: Phoenix-4.5](https://www.tavus.io/blog/phoenix-4-5)
- Anam: because motion is separated from rendering, any face can be animated without retraining, and custom avatars come from a single image "almost instantly". — [Anam blog: Cara-3](https://anam.ai/blog/cara-3-interactive-avatars)
- Runway Characters builds an avatar from one reference image. Google Gemini Live Avatar custom avatars are allowlist-only. — [Fora Soft](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call)

### Inferences
- The "listening" segment of the training video exists so the model can learn the person's idle and listening micro-motion as well as their speaking motion.
- Fine-tuned replicas still score higher than zero-shot. Phoenix-4.5 Elo: 1069 fine-tuned vs 1002 zero-shot. — [Tavus blog](https://www.tavus.io/blog/phoenix-4-5)

### Gaps
- Replica requirements for HeyGen LiveAvatar, Simli, Beyond Presence, Hedra, D-ID and LemonSlice were not retrieved.

## 6. Compute, frame rate, encoding and streaming setup (including how the avatar gets into Google Meet)

### Takeaway
- **Frames:** avatars render at about 25–40 fps, at 512×512 face crops up to 1080p frames.
- **Compute:** single-stream research models run on an RTX 4090. Vendors batch sessions on H100/H200-class GPUs; bitHuman is a CPU-only outlier.
- **Transport:** output is streamed over WebRTC (Daily, LiveKit or Janus).
- **Into Google Meet:** a meeting-bot service such as Recall.ai joins as a participant and pipes the avatar stream into the bot's camera.

### Cited Findings
- Frame rates and sizes:
  - Tavus Phoenix-4: 1080p at 40 fps (vendor claim). — [Fora Soft](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call)
  - Phoenix-4.5: about 35–40 fps end-to-end on slower machines. — [Tavus blog](https://www.tavus.io/blog/phoenix-4-5)
  - Anam Cara-4: 25 fps at 1152×768. — [Cody](https://meetcody.ai/blog/real-time-ai-avatar-models-compared/)
  - VASA-1: 512×512 at 40 fps on an RTX 4090. — [arXiv 2404.10667](https://arxiv.org/pdf/2404.10667)
- GPU and compute:
  - Anam Cara-3: about 70 ms TTFF on an H200, with many sessions per GPU. — [Anam blog](https://anam.ai/blog/cara-3-interactive-avatars)
  - LivePortrait: 12.8 ms/frame on an RTX 4090. — [arXiv 2407.03168](https://arxiv.org/abs/2407.03168)
  - MuseTalk: 30+ fps on a V100. — [Fora Soft](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call)
  - bitHuman: CPU-only (x86_64/arm64). — [Fora Soft](https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-time-avatar-lipsync-in-call)
- Transport:
  - Tavus: WebRTC over Daily. LemonSlice: Daily. D-ID: WebRTC over Janus. bitHuman: LiveKit. HeyGen, Simli, Beyond Presence: LiveKit and Pipecat plugins. — [Cody](https://meetcody.ai/blog/real-time-ai-avatar-models-compared/)
  - LiveKit lists 16 avatar plugins. — [Stork](https://www.stork.ai/blog/livekit-avatar-plugins-compared) (title only)
- Meeting bots (Recall.ai Output Media):
  - The bot's camera or screenshare can show a webpage (`kind: "webpage"`), a LiveKit agent stream (`output_media.camera.kind: "livekit"`) or a Pipecat stream (`"pipecat"`).
  - Supported on Google Meet, Teams and Webex.
  - The `web_4_core` bot variant is "sufficient for most Output Media use cases". Use a larger variant if video is choppy.
  - [Recall.ai docs: Output Media](https://docs.recall.ai/docs/stream-media); [Recall.ai agents](https://www.recall.ai/agents); [LiveKit blog](https://livekit.com/blog/bring-livekit-agents-into-zoom-google-meet-and-microsoft-teams-with-recall-ai) (search-result summaries)
- Google Meet bots can hit a sign-in disclaimer or waiting room. Recall suggests having the bot sign in. — [Recall.ai Google Meet FAQ](https://docs.recall.ai/docs/google-meet-faq); [Telnyx digital avatars](https://developers.telnyx.com/docs/meeting/digital-avatars) (search-result summary)
- Latency budget: the HN post on Anam says the avatar model's own share is about 100 ms, and most delay comes from STT, LLM and TTS. — [HN Showcase](https://hnshowcase.com/post/48907348/real-time-avatars-that-change-emotions-as-you-talk) (search-result summary)

### Inferences
- The Artie-style path is: LLM agent → expressive TTS → avatar vendor over WebRTC (LiveKit/Daily) → meeting-bot provider renders it as the bot's camera tile in Google Meet. Meet's own client then re-encodes the stream, typically VP8/VP9/AV1 for Meet. Each hop adds latency, so the 1.2–2.7 s reply medians measured outside Meet are a floor.
- A web_4_core bot instance points to CPU-side browser compositing in the bot. The GPU work happens at the avatar vendor.

### Gaps
- I found no vendor documentation on codec choice (H.264 vs VP8) or bitrate for avatar WebRTC streams. Tavus specifies H.264/AAC only for *training input*.
- I found no measured latency for an avatar rendered *inside* Google Meet via a bot.
- No per-session GPU cost or sessions-per-GPU figure was published by any vendor.
