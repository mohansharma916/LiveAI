# Voice, Emotion and Conversation Stack for Real-Time AI Humans in Live Calls (audio + "brain" side)

Research date: 2026-12-03. Dates of older sources are given inline. "Vendor claim" marks numbers that come only from the vendor and have not been checked independently.

## Q1. Is there public evidence of which voice/LLM vendors Artie uses?

### Takeaway
"Artie" (artie.ai) is Artisan's "AI employees" product, announced on X on Dec 1, 2026. It joins Zoom and Google Meet and is billed per minute for voice and video calls. No public source I found names its voice (STT/TTS/speech-to-speech), avatar, or emotion vendor. The only vendor signal is OpenAI, Anthropic and Google logos next to a "model routing" section on the pricing page. I found no public confirmation that Artie shows a realistic face or emotions on camera.

### Cited Findings
- Artie's site describes AI employees (e.g., "Chief of Staff") and says: "Invite an AI employee to Zoom or Google Meet to talk through the work." Employees "make calls for you and answer calls on their own numbers," can be messaged "by text, Slack, email or WhatsApp," each "has its own computer and works in the apps you connect" (3,500+ apps), and they "build context around your people, projects and decisions, within the access you grant" and "develop reusable skills for recurring work." The page names no voice, TTS, LLM or avatar vendor. — [artie.ai](https://artie.ai/)
- Pricing: "Voice and phone calls: 10 credits a minute"; "Video calls and meetings: 20 credits a minute." The page shows OpenAI, Anthropic and Google logos near a model-routing section ("The right model for each step." / "Small steps use fast, low-cost models. Hard steps get the best one."). No voice or avatar provider is named. — [artie.ai/pricing](https://artie.ai/pricing)
- Launch post by Jaspar Carmichael-Jack: "Introducing Artie: AI employees for enterprise teams. Autonomous colleagues (not assistants) with company emails, phones and computers who work in Slack and join Zoom calls." — [X post](https://x.com/jasparcjack/status/2127801987513323716)
- The launch video (Dec 1, 2026, 2:33) is a dialogue in which people argue over whether Artie is human ("Artie's a human. I was on the phone with him earlier."). It says the workers have "computers, phone numbers, email addresses, and a seat in video calls." The maker is Artisan (YC; previously built "Ava," an AI sales employee), with co-founders Jaspar Carmichael-Jack and Sam Stallings and $35M raised. No technology vendor is named. — [launchvideo.com directory](https://www.launchvideo.com/directory/artie)
- An aggregator lists $35M raised, roles (Chief of Staff, software engineer, designer, recruiter, marketer), a "digital twin" variant that "learns your preferences," and deployment by "Artie's engineers per customer." It describes no face, voice or avatar and names no vendors. — [AGI Hunt](https://agihunt.info/en/p/1a2329764d5ee574aa04fba9fdf)
- A directory snippet seen only in search results (the page returned 403 when fetched) says Artie speaks via audio, shares its screen, and talks with participants in Google Meet. Not verified. — [There's An AI For That](https://theresanaiforthat.com/ai/artie/)

### Inferences
- "Has its own computer" plus "join Zoom/Meet" suggests Artie joins meetings as a participant from a cloud VM or browser (a meeting-bot pattern), not through an official Meet media API. This is inference, not confirmed.
- Video meetings cost twice as many credits as voice calls (20 vs 10/min). That fits an extra per-minute video cost, such as avatar rendering or video perception, but it does not prove Artie shows a rendered face.
- The OpenAI/Anthropic/Google logos suggest the agent's "brain" is a router across frontier text LLMs. That points toward a cascaded design, or a speech front end delegating to backend LLMs, rather than one speech-to-speech model doing everything. This is inference only.
- The user's description of Artie as an "AI human" with a realistic face and emotions matches Tavus-style products. Tavus advertises agents with an emotionally expressive face that join Zoom/Google Meet ([tavus.io](https://www.tavus.io/)). There is no evidence that Artie uses Tavus. A different product also named "Artie" may exist that I did not find.

### Gaps
- No job posts, engineering blog, docs or demo teardown naming Artie's STT, TTS, speech-to-speech, avatar or emotion vendors were found.
- No confirmation that Artie renders a face or expresses emotion on video. The launch video description only confirms a realistic-enough voice for a comedic "is he human?" premise.

## Q2. Cascaded (STT -> LLM -> TTS) vs native speech-to-speech: architectures and tradeoffs

### Takeaway
As of late 2026 both architectures are in production. Cascades still give the most control: instruction following, tool calls, context editing, and the ability to choose a separately emotive TTS. Native speech-to-speech and full-duplex models keep prosody and paralinguistic cues and handle backchannels and overlap better. The newest designs are hybrids: a full-duplex speech "front end" that delegates reasoning and tools to a backend text LLM (OpenAI GPT-Live-1, Hume EVI 3's parallel reasoning). Measured latency of hosted speech-to-speech APIs is not reliably lower than a well-tuned cascade.

### Cited Findings
**Cascaded pipeline (the production default)**
- The Pipecat/Daily primer (updated June 2026) says cascades are the architecture of almost all production agents. Reasons given: better instruction following, more reliable function calling, lower cost, and more configurable context management. It finds speech-to-speech models "in practice" slower than a well-tuned cascade, weaker at instructions and tools, limited in context manipulation, weak at transcription, and about 3-5x the cost of a GPT-4.1 agent. They are much better on mixed-language speech. — [voiceaiandvoiceagents.com](https://voiceaiandvoiceagents.com/)
- AWS states the multi-model pipeline (STT, then LLM, then TTS) loses tone and speaking style. Nova Sonic unifies understanding and generation and adapts its spoken response to the input's prosody (pace, timbre) over bidirectional streaming (Nova Sonic launched Apr 2025; a Nova 2 Sonic guide now exists). — [AWS Nova Sonic docs](https://docs.aws.amazon.com/nova/latest/userguide/speech.html); [AWS blog](https://aws.amazon.com/blogs/aws/introducing-amazon-nova-sonic-human-like-voice-conversations-for-generative-ai-applications)

**Native speech-to-speech and full-duplex models**
- Kyutai Moshi (Sep 2024): a full-duplex speech-text foundation model. It models its own speech and the user's speech as separate parallel streams and predicts time-aligned text tokens before audio tokens ("Inner Monologue"). Theoretical latency is 160 ms, about 200 ms in practice. It handles overlaps and interruptions because it has no explicit speaker turns. — [arXiv 2410.00037](https://arxiv.org/abs/2410.00037)
- NVIDIA PersonaPlex (Jan 2026): an open full-duplex model built on Moshi. A "Hybrid System Prompt" combines a text prompt (role, background, scenario) with a voice prompt (audio sample, enabling zero-shot voice cloning). Dialog Naturalness MOS on Full-Duplex-Bench is reported at 3.90 vs 3.11 for Moshi. — [arXiv 2602.06053](https://arxiv.org/abs/2602.06053); [NVIDIA research page](https://research.nvidia.com/labs/adlr/personaplex); 7B / 24 kHz per [The Decoder](https://the-decoder.com/nvidia-open-sources-personaplex-a-voice-ai-that-listens-and-talks-at-the-same-time/)
- Sesame CSM (Feb 27, 2025): two autoregressive Llama-variant transformers over Mimi split-RVQ tokens (12.5 Hz; one semantic codebook plus N-1 acoustic codebooks). The backbone predicts codebook 0 and a small decoder predicts the rest. Sizes: 1B/100M, 3B/250M, 8B/300M. Trained on about 1M hours. It uses conversation history to pick a contextually fitting prosody (the "one-to-many problem"). Without context, raters had no preference between CSM and human speech. With 90 s of context, raters still preferred human recordings. CSM does not model turn-taking, pauses or pacing, and Sesame names full-duplex models as the future direction. — [Sesame research](https://sesame.com/research)
- Sesame launched consumer iOS (May 28, 2026) and Android apps with four characters, each with its own memory across voice and text. Secondary sources conflict on whether a production voice API exists; only CSM-1B is open-weight. — [Enterprise DNA](https://enterprisedna.co/resources/news/sesame-ios-voice-ai-agents-oculus-founders-2026/); [ChatAI](https://www.chatai.com/posts/sesame-launches-voice-first-ai-agents-with-memory-search-and-personality); [OrcaRouter](https://www.orcarouter.ai/th/blog/sesame-preview-android-launch)
- Hume EVI 3 (May 29, 2025): "the same intelligence handles transcription, language, and speech." One autoregressive model handles text and voice tokens. The system prompt contains both text and voice tokens to set style and voice. Context can be injected while it is speaking. Reasoning models and web search run in parallel ("think fast and slow"). It can speak with any of 100k+ prompt-designed voices without fine-tuning. Vendor claim: "under 300ms on state-of-the-art hardware." Hume's own measured web-app latency was ~1.2 s average (0.9-1.4 s), vs Sesame ~1 s, Gemini Live ~1.5 s, GPT-4o Realtime ~2.6 s (May 2025 measurements). — [Hume EVI 3 blog](https://www.hume.ai/blog/introducing-evi-3)
- OpenAI GPT-Live-1 (ChatGPT July 8, 2026; API Sep 10, 2026): full-duplex. It "listens and speaks at the same time" and responds to interruptions and acknowledgements as they happen "while delegating deeper reasoning to the back end." It can delegate reasoning and tools to a backend text model (e.g., GPT-6 Astra or a third-party model). Steering is through the system prompt (tone, pace, style), with no explicit emotion controls described. It improves Full Duplex Bench by 30 points over GPT-Realtime-2.1. The voice layer costs $0.05/min, with the backend billed separately. — [OpenAI announcement](https://openai.com/index/introducing-gpt-live-1-in-the-api/); [TechCrunch, Jul 8 2026](https://techcrunch.com/2026/07/08/openai-releases-new-voice-models-for-more-natural-live-conversations/). The ChatGPT release notes list GPT-Live-1.1 (Oct 15, 2026). — [OpenAI release notes](https://help.openai.com/en/articles/6825453-chatgpt-release-notes)
- Google: Gemini 3.1 Flash Live does "not yet" support affective dialog (responding to users' emotional expressions) or proactive audio (respond only when relevant). Both features exist on the older 2.5 native-audio Live models. — [Google AI docs](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-live-preview); [LiveKit Gemini plugin](https://docs.livekit.io/agents/models/realtime/plugins/gemini/); [Vertex 2.5 native audio](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/models/gemini/2-5-flash-live-api)

**Benchmarks (late 2026)**
- Artificial Analysis Speech-to-Speech leaderboard (page undated; cascaded-systems note says "As of November 2026"). Selected rows (STS Index / Big Bench Audio / Conversational Dynamics / time to first audio):
  - Phonic 1.1 (High): 89.1 / 99.5% / n/a / 0.80 s
  - Grok Voice 3.0: 86.9 / 98.5% / 97.0% / 0.81 s
  - Gemini 4 Live (High): 83.4 / 98.3% / 94.5% / 0.39 s
  - GPT-Live-1 (Astra, medium): 83.2 / 90.1% / 94.9% / 1.34 s
  - Eleven Realtime v1 Max: 77.3 / 98.8% / 94.1% / 0.57 s
  - GPT-Realtime-2.1 High: 75.2 / 95.8% / 95.7% / 1.21 s
  - GPT Realtime (Aug '25): 69.1 / 83.3% / 93.9% / 0.98 s

  "Conversational dynamics" is a weighted subset of Full-Duplex-Bench v1/v1.5 (pause handling, turn-taking, interruption, backchannel). Time to first audio is measured on Big Bench Audio question files, not live calls. — [Artificial Analysis S2S](https://artificialanalysis.ai/speech-to-speech)
- "People Making Conversation" (arXiv, Oct 8, 2026; NeurIPS 2026 workshop) tested GPT Realtime, Gemini 3.1 Flash Live, Grok Voice, PersonaPlex and Moshi on 427 pauses and 482 turn ends from unscripted conversations:
  - Hosted APIs respond at almost every pause. Their latency is ~1-4 s with silence endpointers and ~8 s with semantic turn detection.
  - Only the full-duplex models (PersonaPlex, Moshi) regularly stay silent, and only they interrupt within human reaction time.
  - Hosted systems give longer replies than the human.
  - Full-duplex models recall far less of the conversation (17-22% judge-scored, vs 41-60% for hosted).

  — [arXiv 2610.12802](https://arxiv.org/abs/2610.12802)
- Externally measured Spanish phone-negotiation test (Nov 14, 2026), median listener-side latency to content response:
  - Pipecat cascade 2,616 ms; LiveKit cascade 3,090 ms; GPT-Live 2,444.8 ms. GPT-Live's advantage over Pipecat is not statistically significant.
  - GPT-Live WER was 1.47% vs 4.93-6.03% for the cascades. Amount errors were 2.86% vs ~13%.
  - Cascades with default settings stopped at almost every backchannel. An "ok" spoken over the agent was logged as agreement in 3/15 Pipecat and 2/15 LiveKit calls, and 0 GPT-Live calls.
  - A tool call added 0.9-1.1 s in every architecture. Framework self-reported latency understated the listener-side wait by 9-22%.

  — [arXiv 2611.19118](https://arxiv.org/abs/2611.19118)

### Inferences
- For an "AI human" in a meeting, the choice trades emotional and turn-taking realism (speech-to-speech or full-duplex) against control (cascade). A cascade allows tool calls, memory injection, a persona-locked cloned voice, and a deterministic transcript for the avatar's lip-sync. The industry is moving to hybrids: a fast full-duplex front end for listening, backchannels and prosody, plus a slower text LLM back end for reasoning and tools.
- Since Artie routes across OpenAI/Anthropic/Google text models (Q1), a cascade or a "speech front end plus text backend" design is more consistent with the evidence than a pure single speech-to-speech model.

### Gaps
- No independent measurement of Gemini 4 Live or GPT-Live-1 latency in live conversation (vs benchmark question files) was found besides the Spanish study.
- Sesame's production model architecture and API status in 2026 are unclear (sources conflict).
- A Sep 2026 paper, "A frontend-backend architecture for tool calls in full-duplex speech models," exists ([arXiv 2609.19334](https://arxiv.org/pdf/2609.19334)) but was not read.

## Q3. Emotional and expressive TTS: how emotion is controlled, and time-to-first-audio

### Takeaway
Emotion control falls into three families:
1. **Inline tags or markup** emitted by the LLM. Examples: ElevenLabs v3/v4 audio tags like [laughs], Cartesia `<emotion value=.../>` and [laughter], Inworld [laugh]/[sigh] and `[speak softly]`.
2. **Free-text acting instructions.** Examples: OpenAI gpt-4o-mini-tts `instructions`, Hume Octave 1 "description."
3. **Implicit context-aware prosody**, where the model infers delivery from the text and prior conversation audio. Examples: Sesame CSM, Hume EVI/Octave, Inworld TTS-2, Cartesia when no emotion is given.

Real-time-class models now advertise roughly 20-200 ms model time-to-first-audio. The most expressive "studio" models (Eleven v3) are not meant for live use.

### Cited Findings
**ElevenLabs**
- Latency, per the models page (medians exclude application and network latency):
  - Eleven v4 Turbo: "median latency of ~100ms"; supports audio tags; the top pick for its Agents Platform "especially for the most expressive delivery."
  - Eleven v3 Conversational: "~165ms"; audio tags; expressive realtime.
  - Flash v2.5: "~100ms"; 32 languages; cost-effective low-latency option.
  - Flash v2: ~135 ms.
  - Eleven v3 (non-conversational) and v4 are not recommended for real-time.
  - The page also lists speech-to-speech agent models "Eleven Realtime v1 Mini/Max" and real-time STT "Scribe v3 Live" (with turn prediction).

  — [ElevenLabs models docs](https://elevenlabs.io/docs/overview/models)
- The Eleven v3 launch (June 2025) introduced inline audio tags such as [excited], [whispers], [sighs]. The original v3 was described as not suitable for real-time and conversational use because of reliability and higher latency. — [ElevenLabs v3 blog](https://elevenlabs.io/blog/eleven-v3); a third-party measurement of v3 latency is 758 ms — [Vapi Humanness Index](https://humannessindex.vapi.ai/models/elevenlabs-eleven-v3)

**Cartesia Sonic-3** (launched Oct 2025)
- `generation_config.emotion` (Beta, English only) or inline SSML `<emotion value="angry"/>`. If omitted, the model infers emotion from the transcript. The emotion must match the text (sad emotion plus "I'm so excited!" works poorly).
- Primary emotions with the best results: neutral, calm, angry, content, sad, scared. Roughly 60 emotions are listed in total.
- `[laughter]` inserts a laugh. Speed is 0.6-1.5 and volume 0.5-2.0, both also as inline SSML. Specific voices are tagged "Emotive."

  — [Cartesia docs](https://docs.cartesia.ai/build-with-cartesia/sonic-3/volume-speed-emotion)
- Latency figures are inconsistent: about 90 ms (standard) and 40 ms (Turbo) model latency per reviews, versus a third-party 50-trial median of 166 ms including network. — [Vapi Humanness Index](https://humannessindex.vapi.ai/models/cartesia-sonic-3). The Pipecat primer's table reports Cartesia Sonic 3.5 with the lowest median TTFA (195 ms) among TTS tested. — [voiceaiandvoiceagents.com](https://voiceaiandvoiceagents.com/)
- Tavus CVI uses Cartesia as its default TTS (ElevenLabs and Azure are alternatives). — [Tavus CVI docs](https://docs.tavus.io/sections/conversational-video-interface/overview-cvi)

**Hume Octave**
- Octave 2 latency is ~100 ms per the docs comparison table vs "under 200ms" in the launch blog (the sources conflict).
- Free-text "acting instructions" are an Octave 1 feature and listed as "coming soon" for Octave 2. Octave 2 supports speed and trailing_silence, voice design (English only), and 11 languages.

  — [Hume TTS docs](https://dev.hume.ai/docs/text-to-speech-tts/overview); [Octave 2 launch](https://hume.ai/blog/octave-2-launch)

**OpenAI**
- gpt-4o-mini-tts takes a free-text `instructions` field (e.g., "Speak in a cheerful and positive tone"), steering accent, emotional range, intonation and impressions. The docs say tts-1, tts-1-hd and gpt-4o-mini-tts are deprecated and shut down Jan 6, 2027, with migration to gpt-realtime-2.1-mini via the Realtime API. — [OpenAI TTS guide](https://developers.openai.com/api/docs/guides/text-to-speech); [model page](https://developers.openai.com/api/docs/models/gpt-4o-mini-tts); [Mar 2025 launch](https://openai.com/index/introducing-our-next-generation-audio-models/)

**Inworld Realtime TTS-2** (Sep 2026)
- It reads the audio context of a multi-turn exchange.
- Non-verbal tags: [laugh], [breathe], [sigh], [cough], [clear throat], [yawn]. One steering tag per turn such as `[speak softly, slower, with warmth]`. Disfluencies are written as text ("um", "uh", "I, I think", "mm-hm").
- The docs stress that TTS-2 "only renders tags that appear in the text," so the system prompt must make the LLM emit them. This is called the single biggest contributor to naturalness.
- `segmenter_strategy: full_turn` preserves intonation across sentences but has the highest TTFA.

  — [Inworld naturalness docs](https://docs.inworld.ai/realtime/usage/naturalness)
- Latency (vendor claims): a Flash variant at 20 ms TTFA (server-side P90) vs 100 ms for inworld-tts-2. A press release claims under 100 ms at P99. — [Inworld TTS release notes](https://docs.inworld.ai/release-notes/tts); [BusinessWire, Sep 2026](https://www.businesswire.com/news/home/20260902226008/en/)

**Leaderboard**
- The Artificial Analysis TTS arena currently shows Qwen-Audio-3.1-TTS-Plus with the top quality Elo (1349). Fish Audio S3 Pro and StepAudio 3 TTS are among the best quality for price. Latency data covers 24 of 29 models over a rolling 7-day window (numbers were not visible in the fetched text). — [Artificial Analysis TTS](https://artificialanalysis.ai/text-to-speech)

### Inferences
- A practical pattern for an emotive "AI human" in a cascade has two parts. First, the LLM writes the reply plus delivery markup (emotion tags, [laughs], fillers), conditioned on perceived user emotion (Q7). Second, a tag-aware low-latency TTS renders it (v4 Turbo, v3 Conversational, Sonic-3, Inworld TTS-2). Without explicit prompting the LLM produces flat, fluent text and the TTS sounds neutral (consistent with Inworld docs and Q6 research).
- Tag-based control has a cost. Sentence-level streaming (needed for low TTFA) limits cross-sentence intonation, so vendors expose a latency/naturalness knob (Inworld `full_turn` vs `sentence`).

### Gaps
- Not covered with primary sources: Rime (Arcana), PlayHT, and Google Chirp 3 HD / Gemini TTS emotion controls and TTFA.
- No independent, same-conditions TTFA comparison across ElevenLabs v4 Turbo, Cartesia Sonic-3 and Inworld TTS-2 was retrieved (Artificial Analysis latency values were not visible).

## Q4. Voice cloning: how much audio, instant vs professional

### Takeaway
Instant (zero-shot) clones need about 1-2 minutes of clean single-speaker audio, or a short audio prompt for full-duplex models like PersonaPlex. Professional clones (fine-tuned) need about 30 minutes to 3 hours and several hours of training. Some expressive controls behave differently on professional clones.

### Cited Findings
- ElevenLabs Instant Voice Cloning needs 1-2 minutes of good audio. Professional Voice Cloning needs 30-180 minutes (about 30 minutes recommended; 3 hours optimal). PVC fine-tuning takes about 3-6 hours. Audio should be clean, one speaker, MP3 192 kbps+ (WAV usually gives no extra quality). — [ElevenLabs voice cloning docs](https://elevenlabs.io/docs/product-guides/voices/voice-cloning); [ElevenLabs API concepts](https://elevenlabs.io/docs/eleven-api/concepts/voice-cloning); [ElevenLabs blog](https://elevenlabs.io/blog/instant-vs-professional-voice-cloning)
- Cartesia: request-time speed control works with Instant Voice Clones, but Professional Voice Clones don't support it. — [Cartesia docs](https://docs.cartesia.ai/build-with-cartesia/sonic-3/volume-speed-emotion)
- Inworld: professional voice cloning and steering instructions are supported on inworld-tts-2. — [Inworld TTS release notes](https://docs.inworld.ai/release-notes/tts)
- PersonaPlex does zero-shot voice cloning from a voice-prompt audio segment in its system prompt. — [arXiv 2602.06053](https://arxiv.org/abs/2602.06053)
- Hume EVI 3 speaks in any of 100k+ custom voices (prompt-designed) without per-speaker fine-tuning. — [Hume EVI 3 blog](https://www.hume.ai/blog/introducing-evi-3)
- OpenAI GPT-Live-1 custom voices require contacting sales. — [OpenAI announcement](https://openai.com/index/introducing-gpt-live-1-in-the-api/)

### Inferences
- A consistent "AI human" voice usually means a fixed instant or professional clone or a designed voice ID, reused across all calls. For speech-to-speech APIs, voice choice is often limited to preset voices unless enterprise custom voices are arranged. This is a control argument for cascades.

### Gaps
- Minimum audio for Cartesia, Inworld and Hume clones was not retrieved.

## Q5. Speech-to-text for live calls: latency and endpointing

### Takeaway
Live-call STT has merged with turn detection. Deepgram Flux, AssemblyAI's Universal-Streaming line and ElevenLabs Scribe v3 Live all emit "turn-complete" transcripts. Typical streaming STT adds about 100-300 ms. The real latency lever is how fast end of turn is declared, and speculative "eager" end-of-turn can save another 150-250 ms at the cost of extra LLM calls.

### Cited Findings
- Deepgram Flux (Oct 1, 2025): one model does both transcription and turn detection.
  - Events: StartOfTurn (trigger barge-in), EndOfTurn, EagerEndOfTurn (speculative start), TurnResumed (cancel the speculative reply).
  - Claims: 200-600 ms lower agent latency vs pipeline approaches; p90 ~1 s, p95 ~1.5 s EndOfTurn; ~30% fewer false interruptions; WER equal to Nova-3.
  - `eot_threshold` default is 0.7; `eot_silence_threshold_ms` default is 5000. With `eager_eot_threshold` at 0.3-0.5, EagerEndOfTurn arrives 150-250 ms earlier but causes 50-70% more LLM calls.

  — [Deepgram Flux blog](https://deepgram.com/learn/introducing-flux-conversational-speech-recognition)
- Flux is English-only and streaming-only; Deepgram recommends Nova-3 for pure transcription. — [Deepgram Nova-3 migration docs](https://developers.deepgram.com/docs/flux/nova-3-migration)
- A developer reported fixing OpenAI Realtime over-interruption by disabling server VAD and using Deepgram Flux for turn detection (forum report, anecdotal). — [OpenAI community forum](https://community.openai.com/t/realtime-api-interrupts-too-aggressively-on-filler-words-hmm-ok-etc/1378522)
- AssemblyAI:
  - Newer streaming models end turns by checking for terminal punctuation after a silence threshold, with a forced end at max silence (`min_turn_silence` / `max_turn_silence`). The legacy Universal-Streaming used a confidence threshold.
  - Universal-3.6 Pro Realtime is reported at a 307 ms median to final transcript on Pipecat's open STT benchmark (vendor-reported).
  - AssemblyAI recommends measuring time-to-final-transcript for agents.

  — [AssemblyAI voice agent best practices](https://www.assemblyai.com/docs/voice-agent-best-practices); [AssemblyAI real-time STT guide](https://assemblyai.com/blog/best-api-models-for-real-time-speech-recognition-and-transcription); [AssemblyAI evaluation docs](https://assemblyai.com/docs/streaming/evaluations/voice-agents)
- ElevenLabs Scribe v2 Realtime: "median time to committed transcript of ~150ms." Its successor, Scribe v3 Live, adds turn prediction. — [ElevenLabs models docs](https://elevenlabs.io/docs/overview/models)
- The Pipecat primer names NVIDIA, Deepgram, Soniox, Cartesia, AssemblyAI and Speechmatics as on its STT latency-accuracy frontier. Its sample budget gives "transcription and endpointing" 300 ms. — [voiceaiandvoiceagents.com](https://voiceaiandvoiceagents.com/)
- Batch (non-streaming) STT adds 600-1,200 ms before the LLM call. STT first partial is 100-250 ms with ≤50 ms audio chunks. — [Softcery, May 22 2026](https://softcery.com/lab/voice-agent-latency-budget-microphone-to-speaker)
- Native speech models can transcribe more accurately than cascades on hard content (GPT-Live WER 1.47% vs 4.93-6.03% for cascades on Spanish numbers and amounts). — [arXiv 2611.19118](https://arxiv.org/abs/2611.19118)

### Inferences
- In a multi-party Google Meet call, STT also needs speaker separation or diarization and robustness to cross-talk. Single-user voice-agent STT benchmarks don't measure this.

### Gaps
- No primary latency data for Speechmatics or for streaming Whisper variants (e.g., whisper-streaming, faster-whisper) was retrieved. Whisper is natively a batch model, and streaming wrappers were not researched here.
- Multi-speaker (meeting) diarization latency for these models was not covered.

## Q6. Turn-taking: VAD, semantic end-of-turn, barge-in, backchannels, fillers and disfluencies

### Takeaway
Production stacks layer several mechanisms:
1. A cheap acoustic VAD (Silero).
2. A semantic or acoustic end-of-turn model (Smart Turn, LiveKit turn detector, Deepgram Flux, OpenAI semantic_vad, Tavus Sparrow).
3. Fully cancellable pipelines for barge-in, plus classifiers that separate real interruptions from backchannels ("mm-hmm").

Benchmarks disagree widely, and default cascade settings still often mistake backchannels for interruptions. Sounding human also requires the agent to produce backchannels, fillers and disfluencies. LLMs almost never do this unprompted.

### Cited Findings
**VAD**
- Silero VAD: under 1 ms per 30+ ms chunk on one CPU thread, ~2 MB model, 8/16 kHz, trained on 6,000+ languages, MIT license. — [Silero VAD GitHub](https://github.com/snakers4/silero-vad)
- The Pipecat primer recommends layers:
  - VAD with a ~200 ms trigger (Silero).
  - Smart Turn, an open native-audio model that runs in parallel with STT, decides in ~30 ms on CPU, reaches a decision ~250 ms after a pause, and covers 23 languages.
  - Optionally, "LLM single-token tagging": the LLM's first token signals respond now / short wait (5 s) / long wait (10 s), and the token is stripped before TTS.

  — [voiceaiandvoiceagents.com](https://voiceaiandvoiceagents.com/)

**OpenAI Realtime turn detection**
- `server_vad` (threshold, prefix_padding_ms, silence_duration_ms) vs `semantic_vad`, which "chunks the audio when the model believes based on the words said by the user that they have completed their utterance."
- `eagerness` low/medium/high/auto tunes the maximum wait timeout. `interrupt_response` and `create_response` apply to speech-to-speech sessions.

  — [OpenAI VAD guide](https://developers.openai.com/api/docs/guides/realtime-vad)
- Developer reports say semantic VAD misses short utterances and server VAD interrupts on fillers ("hmm," "ok"). These are anecdotal. — [OpenAI forum 1](https://community.openai.com/t/realtime-api-interrupts-too-aggressively-on-filler-words-hmm-ok-etc/1378522); [OpenAI forum 2](https://community.openai.com/t/issues-with-realtime-turn-taking/1369161)

**End-of-turn model comparisons** (conflicting)
- Speko vendor benchmark (200 English clips):
  - Smart Turn v3.2: 94.0% accuracy, 1.0% false cutoffs, ~32 ms CPU.
  - LiveKit Intl v0.4.1: 87.0%, 12% false cutoffs, ~29 ms.
  - LiveKit EN v1.2.2: 82.0%, 23% false cutoffs, ~5 ms.

  — [Speko benchmarks](https://benchmarks.speko.ai/turntaking/)
- VoxTurn preprint (Oct 2026), framework replay:
  - Default Smart Turn v3 cut off 45.3% of turns with a 1.32 s average delay in Pipecat.
  - LiveKit v1-mini: 18.0% cut-off, 0.73 s.
  - VoxTurn: 16.7%, 0.36 s.

  — [arXiv 2610.21150](https://arxiv.org/abs/2610.21150)
- The Voice-Light paper reports mean latencies of 684 ms (Smart Turn v3.2) and 654 ms (LiveKit v1-mini). Neither beat a simple Silero VAD baseline on its joint accuracy and latency gate. — [arXiv 2609.20995](https://arxiv.org/abs/2609.20995)
- A hierarchical EOT paper measured a median 900 ms detection latency for Smart Turn and calls it precision-oriented. — [arXiv 2603.13379](https://arxiv.org/abs/2603.13379)

**Interruptions vs backchannels**
- LiveKit Agents 1.5.0 introduced "adaptive interruption handling." An audio ML model separates real barge-ins from backchannels ("mm-hmm"), coughs, sighs and noise. It is the default on LiveKit Cloud or dev mode when an STT is used. Knobs include minimum speech duration, minimum word count, and a `backchannel_boundary` cooldown at turn edges. — [LiveKit 1.5.0 release](https://community.livekit.io/t/python-agents-1-5-0-released/619); [LiveKit turns docs](https://docs.livekit.io/agents/logic/turns/); [LiveKit blog](https://livekit.com/blog/turn-detection-and-interruption-handling)
- Outside LiveKit Cloud, agents default to the small on-CPU turn detector v1-mini and plain VAD interruptions. — [Flavio Copes LiveKit tutorial](https://flaviocopes.com/livekit/)
- In the Spanish phone test, default Pipecat and LiveKit stopped on 26/28 and 21/22 backchannels ("ajá"). — [arXiv 2611.19118](https://arxiv.org/abs/2611.19118)
- Pipecat guidance on interruptions:
  - Every stage must be cancellable and client playout flushed.
  - Use VAD start-length and confidence tuning against coughs and clicks, and echo protection.
  - Use speaker isolation (e.g., Krisp) against background speech.
  - Use word-level TTS timestamps so the LLM context holds only the words the user actually heard before interrupting.

  — [voiceaiandvoiceagents.com](https://voiceaiandvoiceagents.com/)
- Deepgram Flux StartOfTurn triggers barge-in, and TurnResumed cancels speculative replies. — [Deepgram Flux blog](https://deepgram.com/learn/introducing-flux-conversational-speech-recognition)

**Tavus Sparrow** (vendor)
- Sparrow handles turn-taking and interruptibility, deciding when to speak or listen. Sparrow-0 (Mar 2025) "analyzes tone, pacing, and intent." Raven-1 helps Sparrow tell a thinking pause from a finished turn. — [Tavus CVI docs](https://docs.tavus.io/sections/conversational-video-interface/overview-cvi); [Tavus on X](https://x.com/tavus/status/1897700456983671129); [Tavus Raven-1 blog](https://www.tavus.io/blog/raven-1-bringing-emotional-intelligence-to-artificial-intelligence)

**Full-duplex models**
- Only full-duplex models (Moshi, PersonaPlex) regularly stay silent at pauses and interrupt within human reaction time. — [arXiv 2610.12802](https://arxiv.org/abs/2610.12802)
- GPT-Live-1 handles acknowledgements and interruptions natively. Speak reported about 80% fewer interruptions during learners' thinking pauses vs turn-based systems. — [OpenAI announcement](https://openai.com/index/introducing-gpt-live-1-in-the-api/)

**Producing human-sounding speech** (backchannels, fillers, disfluencies)
- In a 2026 user-simulator study, instruction-tuned LLMs produced roughly zero fillers per 1,000 words unless prompted. When prompted, they front-loaded fillers at the start of turns, which is unnatural. — [arXiv 2610.11015](https://arxiv.org/html/2610.11015v1)
- Inworld prompts the LLM for 0-2 disfluencies per turn ("um," "well," self-repairs "I, I think," backchannels "mm-hm"), at most one non-verbal tag per turn, and 5-10-word turns. A backchannel is often an entire turn. The provider also offers optional `backchannel` and `responsiveness` settings to fill dead air. — [Inworld naturalness docs](https://docs.inworld.ai/realtime/usage/naturalness)
- CHI 2025: voice agents supporting backchannels and interruptions felt more natural to older adults. Predefined fillers can mask response-generation delay. — [ACM CHI 2025](https://dl.acm.org/doi/10.1145/3706598.3714228)
- Fillers ("uh," "um") can lower perceived intelligence and likeability of conversational agents. — [Jeong, Lee & Kang (ResearchGate)](https://www.researchgate.net/publication/332776284_Exploring_Effects_of_Conversational_Fillers_on_User_Perception_of_Conversational_Agents)
- Disfluent speech agents also affect users' partner models and perspective-taking. — [arXiv 2507.18315](https://arxiv.org/pdf/2507.18315)
- Sesame lists "conversational dynamics" (timing, pauses, interruptions, emphasis) as a pillar of "voice presence." — [Sesame research](https://sesame.com/research)

### Inferences
- A meeting setting is harder than 1:1. The agent must decide whether it is being addressed at all (Gemini's "proactive audio" targets this), handle multiple humans' backchannels, and avoid yielding to every "yeah." Adaptive barge-in classifiers and full-duplex models are better suited than plain VAD.
- Sounding human comes mostly from the LLM prompt (short turns, fillers, backchannels, tags) plus a tag-aware TTS, not from the TTS alone.

### Gaps
- No primary documentation was found on how Smart Turn v3.x works internally (training data, model size) beyond the primer's description.
- No source found on Artie's turn-taking approach.
- A claim seen in search results, that disfluent generated responses led callers to believe they were talking to a human, could not be tied to a specific verified paper.

## Q7. Perceiving the human's emotion (voice prosody, face) and feeding it back

### Takeaway
Two patterns exist:
1. **Implicit.** A native speech model hears prosody directly (Hume EVI 3, Nova Sonic, Gemini 2.5 affective dialog, GPT-Live).
2. **Explicit.** A perception model turns audio and video into text descriptions injected into the LLM context each turn, which also drives the TTS emotion and the avatar's face. Tavus Raven is the clearest documented example.

Standalone emotion-scoring APIs are retreating: Hume's Expression Measurement API is being sunset. Regulation (EU AI Act) restricts emotion inference in workplace and education settings.

### Cited Findings
- Tavus Raven-1 (Feb 10, 2026):
  - Fuses "tone, prosody, facial expression, posture, and gaze into a single perceptual representation." Outputs are natural-language descriptions from "aligning a conversational embedding model to an LLM," e.g., "The speaker is expressing fake enthusiasm with a hint of sarcasm and annoyance" and "The user appears disengaged, looking away from the screen while giving short responses."
  - Audio perception takes under 100 ms. Audio-visual context is "never more than 300ms stale." Total pipeline is "under 600ms" (vendor claims).
  - Descriptions go to the LLM as text, and developers get event callbacks via an OpenAI-compatible tool-calling schema.
  - It informs Sparrow's turn decisions and conditions Phoenix-4 face and voice generation so tone and expression match the user.

  — [Tavus Raven-1 blog](https://www.tavus.io/blog/raven-1-bringing-emotional-intelligence-to-artificial-intelligence)
- Raven-1 output is sent to the LLM with each utterance. An `emotion_recognition` setting toggles biometric emotion inference (full/limited). The docs warn that workplace and education deployments generally should not infer emotion from face or voice under the EU AI Act. Raven-2 exists, but Raven-1 is the default if `perception_model` is omitted. — [Tavus perception docs](https://docs.tavus.io/sections/conversational-video-interface/pal/perception); [BusinessWire, Feb 2026](https://www.businesswire.com/news/home/20260211633777/en/Tavus-Introduces-Raven-1-Bringing-Multimodal-Perception-to-Real-Time-Conversational-AI)
- Shared screens go through the same visual path as the camera feed in Tavus CVI. — [Tavus CVI docs](https://docs.tavus.io/sections/conversational-video-interface/overview-cvi)
- Hume Expression Measurement:
  - The speech prosody model measures "tune, rhythm, and timbre," and a language model scores the tone of words. Results come back as blended emotion scores per window over a WebSocket streaming API.
  - The API "is being sunset" (Playground job creation ended May 14, 2026). Hume now promotes an "Audio Decisions API."

  — [Hume EM FAQ](https://dev.hume.ai/docs/expression-measurement/faq); [Hume streaming docs](https://dev.hume.ai/docs/expression-measurement/websocket); [Hume Audio Decisions page](https://www.hume.ai/expression-measurement-api)
- Hume EVI 3 does emotion understanding from tone, rhythm and timbre within the speech model. Vendor evals claim it beat GPT-4o on 8 of 9 emotions (May 2025). — [Hume EVI 3 blog](https://www.hume.ai/blog/introducing-evi-3)
- Gemini 2.5 native audio "affective dialog" lets the model "understand and respond appropriately to users' emotional expressions." It is not supported on Gemini 3.1 Flash Live. — [Vertex 2.5 native audio docs](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/models/gemini/2-5-flash-live-api); [Google AI docs](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-live-preview)
- Amazon Nova Sonic adapts the delivery of its spoken response to the input's prosody. — [AWS Nova Sonic docs](https://docs.aws.amazon.com/nova/latest/userguide/speech.html)
- Inworld's prompt pattern maps the user's state to a steering tag ("[speak with bright energy, faster, warmer]" for an excited user; "[speak softly, slower, with warmth]" for a vulnerable one). — [Inworld naturalness docs](https://docs.inworld.ai/realtime/usage/naturalness)

### Inferences
- A typical closed loop for an "AI human" in a cascade works like this:
  1. A perception model (or vision LLM on sampled frames plus a prosody model) produces a short text state, e.g., "user sounds frustrated, frowning."
  2. The state is injected into the LLM prompt.
  3. The LLM emits a reply with emotion and steering tags.
  4. The TTS renders the tags, and the avatar engine maps the same emotion and audio to facial expression.

  Tavus documents this loop end to end. Others can build it from components.
- For a workplace product like Artie, EU AI Act limits on emotion inference in the workplace may push vendors to turn off or limit explicit emotion recognition.

### Gaps
- No primary benchmark of general vision LLMs (e.g., GPT/Gemini on webcam frames) for real-time facial-emotion reading in calls was retrieved.
- Hume's replacement "Audio Decisions API" was not researched in detail.

## Q8. Orchestration frameworks and the end-to-end latency budget

### Takeaway
Pipecat (Daily) and LiveKit Agents are the main open orchestration frameworks. Tavus runs its CVI over Daily WebRTC. Realistic voice-to-voice targets are about 800 ms median (Pipecat guidance), with 1.5 s as an acceptable ceiling. Published budgets sum to about 750-1,400 ms. Teams get under 1 s by streaming every stage, using semantic or eager endpointing, picking fast non-reasoning LLMs, sentence-chunked streaming TTS over persistent WebSockets, and co-locating services. Measured listener-side latency in real deployments is often much higher (2.4-3.1 s in one external study), and tool calls add about 1 s.

### Cited Findings
- Pipecat primer (June 2026 update) sample round trip, about 1,293 ms total:

  | Stage | ms |
  |---|---|
  | Mic | 40 |
  | Opus encode | 21 |
  | Network | 10 |
  | Jitter buffer | 40 |
  | Transcription and endpointing | 300 |
  | LLM TTFB | 650 |
  | Sentence aggregation | 20 |
  | TTS TTFB | 120 |
  | Return path (encode, network, jitter buffer, decode, speaker) | ~90 |

  Other points from the primer:
  - Target 1,500 ms voice-to-voice. Humans expect about 500 ms.
  - Pipecat demos reached about 500 ms by co-locating all models on one GPU cluster.
  - LLM TTFT should be ≤600 ms (≤700 ms to first non-thinking token for reasoning models). Watch P95.
  - Provider-reported latency excludes network, so measure from the user's ear.
  - Most-used voice LLMs are GPT-4.1, GPT-5.1 and Gemini 2.5 Flash. Gemini 3 is "too slow for voice."
  - NVIDIA Nemotron 3 Ultra is the first open model at 100% on its 30-turn benchmark with TTFT under 700 ms.

  — [voiceaiandvoiceagents.com](https://voiceaiandvoiceagents.com/)
- Softcery (May 22, 2026) stage budget:
  - Mic 20-60 ms
  - VAD and endpointing 150-400+ ms
  - Jitter buffer 30-80 ms
  - Network RTT 50-150 ms
  - STT first partial 100-250 ms
  - LLM TTFT 300-600 ms
  - TTS TTFA 80-200 ms
  - Playout 40-150 ms
  - Total about 750-1,400 ms (stages overlap)

  Levers:
  - Semantic endpointing saves about 250-350 ms.
  - Speculative execution (eager EOT, hedged LLM calls) saves about 200-600 ms at compute cost.
  - Co-location saves about 70-140 ms.
  - Keep reasoning LLMs and tool calls off the critical path.
  - Barge-in recovery under 200 ms.

  Avatar rendering is not covered. — [Softcery](https://softcery.com/lab/voice-agent-latency-budget-microphone-to-speaker)
- Measured reality: Pipecat 2,616 ms, LiveKit 3,090 ms and GPT-Live 2,444.8 ms median listener-side latency in a Spanish phone task. Tool calls added 0.9-1.1 s. Self-reported framework latency understated the wait by 9-22%. GPT-Live started 800 ms after the end of the line, with about 1,367 ms more from the audio round trip through OpenAI's service. — [arXiv 2611.19118](https://arxiv.org/abs/2611.19118)
- Hosted speech-to-speech time to first audio on benchmark files ranges from 0.39 s (Gemini 4 Live High) and 0.57 s (Eleven Realtime v1 Max) to 1.2-1.35 s (GPT-Realtime-2.1 High, GPT-Live-1 Astra). — [Artificial Analysis S2S](https://artificialanalysis.ai/speech-to-speech)
- Deepgram Flux EagerEndOfTurn gives 150-250 ms earlier start with 50-70% more LLM calls. — [Deepgram Flux blog](https://deepgram.com/learn/introducing-flux-conversational-speech-recognition)
- Tavus CVI layers: Raven (perception), then Sparrow (turn-taking), then STT, then LLM (Tavus-hosted low-latency models or bring-your-own), then TTS (Cartesia default, ElevenLabs, Azure), then Phoenix (real-time face). Transport is WebRTC via Daily. No latency figure is given in the docs. — [Tavus CVI docs](https://docs.tavus.io/sections/conversational-video-interface/overview-cvi). Raven-1's pipeline is claimed at under 600 ms. — [Tavus Raven-1 blog](https://www.tavus.io/blog/raven-1-bringing-emotional-intelligence-to-artificial-intelligence)
- GPT-Live-1 and Hume EVI 3 both separate a fast conversational speech layer from slower reasoning and tools (backend delegation, or parallel "think fast and slow"). — [OpenAI announcement](https://openai.com/index/introducing-gpt-live-1-in-the-api/); [Hume EVI 3 blog](https://www.hume.ai/blog/introducing-evi-3)

### Inferences
- An illustrative sub-1 s cascaded budget for an AI human in Meet, built from the figures above (not a measured system):

  | Stage | ms |
  |---|---|
  | Capture, network and jitter | ~100-150 |
  | Streaming STT with semantic/eager end of turn | ~150-300 after speech stops |
  | Fast LLM TTFT (non-reasoning, short prompt, cached persona) | ~200-400 |
  | First-sentence TTS TTFA | ~80-150 |
  | Avatar first frame | ~100-300 (not sourced here; see face/avatar research) |
  | Egress | ~50-100 |

  That totals about 0.7-1.4 s, so under 1 s needs eager EOT, co-location and short first sentences. Meeting-bot transport through Google Meet adds network hops that a direct WebRTC agent avoids.
- Fillers and backchannels ("mm, let me check that...") are used to hide tool-call or reasoning latency (about 1 s per tool call measured).

### Gaps
- Avatar rendering latency (Phoenix, other talking-head engines) is out of scope here and was not sourced.
- Vapi and Retell orchestration internals were not researched. Their latency claims were not retrieved.
- No measured latency for a Google Meet bot path (Meet's media relay plus bot VM) was found.

## Q9. Memory, persona consistency and tool use during calls

### Takeaway
Persona consistency comes from a fixed system prompt plus a fixed voice. Full-duplex and speech-to-speech models increasingly take a voice prompt as well as a text role prompt (PersonaPlex, Hume EVI 3). Cross-meeting memory is usually an external store (Mem0, Hindsight and others) whose recall is injected into the LLM context before each turn with strict timeouts, because tool-call-based memory adds round-trip latency. Heavy tool use is moved to a backend model or done asynchronously, since each tool call costs about 1 s of dead air.

### Cited Findings
- PersonaPlex Hybrid System Prompt: a text segment (role, background, scenario) is forced onto the agent's text channel while its audio channel stays silent, followed by a voice-prompt segment that sets the voice. — [arXiv 2602.06053](https://arxiv.org/abs/2602.06053)
- Hume EVI 3: the system prompt of text and voice tokens sets language instructions and speaking style. Each custom voice has an inferred personality. Context tokens can be injected mid-speech. — [Hume EVI 3 blog](https://www.hume.ai/blog/introducing-evi-3)
- Sesame defines "consistent personality" (a coherent, reliable presence) as a pillar of voice presence. — [Sesame research](https://sesame.com/research). Sesame's app characters each keep their own memory across voice and text. — [ChatAI](https://www.chatai.com/posts/sesame-launches-voice-first-ai-agents-with-memory-search-and-personality)
- Tavus: the persona (PAL) defines behavior, tone and knowledge and configures the pipeline layers. — [Tavus CVI docs](https://docs.tavus.io/sections/conversational-video-interface/overview-cvi)
- Pipecat Mem0 service stores conversation history and retrieves relevant past context automatically, in background threads, so the event loop is not blocked. — [Pipecat Mem0 docs](https://docs.pipecat.ai/server/services/memory/mem0)
- Hindsight runs a Pipecat FrameProcessor that recalls before each turn and retains after, placed between the user aggregator and the LLM. — [Hindsight Pipecat integration](https://hindsight.vectorize.io/sdks/integrations/pipecat)
- Ormem does background saves and hard-timeout recall (1.5 s default). If memories don't arrive in time, the agent replies without them. — [pipecat-ormem GitHub](https://github.com/ormem/pipecat-ormem)
- Tool-based memory (MCP) only fires when the model calls it and adds a round trip per voice turn, which is why injection-based memory is preferred. — [Cognee GitHub issue](https://github.com/topoteretes/cognee/issues/5632)
- Tool calls added 0.9-1.1 s per call in all tested architectures. — [arXiv 2611.19118](https://arxiv.org/abs/2611.19118)
- GPT-Live-1 delegates tool calls and reasoning to a backend model (e.g., GPT-6 Astra or third-party; an example passes context to Codex and returns the answer). — [OpenAI announcement](https://openai.com/index/introducing-gpt-live-1-in-the-api/)
- Full-duplex models recall far less of the conversation than hosted text-backed systems (17-22% vs 41-60%, judge-scored). — [arXiv 2610.12802](https://arxiv.org/abs/2610.12802)
- Artie's employees "build context around your people, projects and decisions," "develop reusable skills," have their own computer and 3,500+ app integrations, and route steps across models (OpenAI/Anthropic/Google logos). — [artie.ai](https://artie.ai/); [artie.ai/pricing](https://artie.ai/pricing)
- Hume EVI 3 runs reasoning models and web search in parallel while speaking. — [Hume EVI 3 blog](https://www.hume.ai/blog/introducing-evi-3)

### Inferences
- An Artie-like "AI employee" most plausibly splits into two parts. A real-time conversational layer (voice plus optional face) keeps a short persona prompt and injected memory snippets. A separate asynchronous agent (its "own computer," app integrations, model router) does calendar, document and task work and returns results to the conversation. The two-tier billing ("work done during a call uses credits as usual") is consistent with this split, but it is not confirmed.
- Full-duplex models' weak recall suggests text-backed LLMs (cascade or backend delegation) remain necessary for agents that must remember past meetings accurately.

### Gaps
- No primary source describes how Artie (or Tavus) stores and recalls memory across meetings, or how it handles calendar and document tools mid-call.
- Persona-drift measurements over long calls were not found.
