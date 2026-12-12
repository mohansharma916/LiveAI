# How an AI avatar joins Google Meet as a live participant (meeting-integration plumbing)

Research date: 2026-12-03. Each claim carries its source URL. "Confirmed" means stated in a primary source (vendor docs, Google docs/release notes, or source code I read directly). "Inference" means my own reasoning. Code findings come from shallow clones of the `main` branches, read on 2026-12-03: attendee-labs/attendee (last commit 2026-12-02), Vexa-ai/vexa (last commit 2026-11-04) and screenappai/meeting-bot (last commit 2026-08-28).

---

## Q1. How does "Artie" join Google Meet calls?

### Takeaway
The only "Artie" I could find is artie.ai, which sells "AI employees" and an "AI Chief of Staff". It says Artie joins Google Meet when you add its email address to the calendar invite. Its site shows Artie as a named tile in a Meet mockup. It does not say anything about the video/face technology, the vendors behind it, lobby handling, or AI labelling. The underlying plumbing is not disclosed.

### Cited Findings
- Artie's product page tells users to "Add his email address to your Google Meet invite". So Artie is invited through the calendar like any other attendee, not by pasting a link. — [artie.ai/employees/artie](https://artie.ai/employees/artie)
- "Artie has his own phone number, so you can call him directly" and "Message him in your apps or at his own email address." — [artie.ai/employees/artie](https://artie.ai/employees/artie)
- The homepage says "Invite an AI employee to Zoom or Google Meet to talk through the work" and "Your AI employees can make calls for you and answer calls on their own numbers." — [artie.ai](https://artie.ai/)
- The site shows a Google Meet mockup with a participant tile labelled "Artie" and a video image. It does not describe the avatar tech, voice or emotion engine, any technology partner (Recall, Tavus and so on), whether a Google account is needed, lobby admission, or any AI disclosure. — [artie.ai](https://artie.ai/); [artie.ai/employees/artie](https://artie.ai/employees/artie)
- A web search for "Artie AI human Google Meet face voice" found no third-party technical write-up, teardown or vendor case study about Artie. — (search performed 2026-12-03; no source to cite)
- The same pattern exists elsewhere and is documented. Tavus "PALs" get "a real, invitable email address" (example `anna@tavusinvite.com`). You add it as a guest on a calendar event that has a Meet link. The PAL accepts the invite and "joins the call about one minute before the start time", or "shortly after the invite is accepted" if the meeting is already running. It "participates with its face's likeness and voice". — [Tavus PAL meetings docs](https://docs.tavus.io/sections/conversational-video-interface/pal/meetings.md)

### Inferences
- Artie's email-address-on-the-invite flow matches the Tavus PAL pattern and the calendar-integration pattern of meeting-bot APIs. The bot's mailbox or calendar receives the invite, the system extracts the Meet URL, and it schedules a bot to join just before the start time. I could not confirm whether Artie's address belongs to a real Google Workspace account (which would make it a signed-in bot that skips the lobby because it is on the invite; see Q7) or is just a mail endpoint that triggers an anonymous guest bot.
- Google provides no official API for a third party to *send* camera or mic media into Meet (Q4). So Artie almost certainly appears as a browser-automation bot, either built in-house or bought from a provider such as Recall.ai, Attendee, MeetStream or Tavus. That bot exposes generated avatar video and TTS audio as its camera and microphone (Q2, Q3). This is inference: no source names Artie's vendor.
- The user described Artie as "an AI human with a realistic face, voice and emotions". The artie.ai pages I read do not use that wording, so this may be a different product with the same name. Treat the identification as uncertain.

### Gaps
- Not found: Artie's meeting vendor, avatar or rendering engine, whether its Google identity is signed in or anonymous, how it is labelled in the call, and its latency. Its public pages don't say, and no third-party analysis turned up.

---

## Q2. Approach 1: browser bots that drive a real Chrome inside Meet, and how open-source bots inject and capture media

### Takeaway
Every working open-source Meet bot runs a full, headful Chrome (Selenium, Playwright or Puppeteer) on a virtual X display (Xvfb). It joins through the normal Meet web UI, either as an anonymous guest or as a signed-in Workspace user. It hears other participants by hooking WebRTC (`RTCPeerConnection` / `ontrack` with `MediaStreamTrackProcessor`) or by tapping audio elements with WebAudio. It "speaks" and "shows a face" in one of two ways:
- **(a) JS-level:** override `navigator.mediaDevices.getUserMedia` so Meet receives synthetic `MediaStreamTrack`s (Attendee).
- **(b) OS-level:** a PulseAudio null-sink and remapped source that Chrome treats as its microphone (Vexa).

Fake-device Chrome flags handle permissions and placeholder devices.

### Cited Findings
**Why a full browser is needed**
- Attendee's README: "Google Meet doesn't provide any support at all, so you need to run a full instance of Google Meet in Chrome." — [attendee README](https://github.com/attendee-labs/attendee)

**Chrome launch flags (verbatim from code)**
- Attendee's meeting-bot Chrome (Selenium/chromedriver) uses:
  - `--autoplay-policy=no-user-gesture-required`
  - `--use-fake-device-for-media-stream`
  - `--use-fake-ui-for-media-stream` (auto-grants camera and mic permission)
  - `--window-size=<frame size>`, `--start-fullscreen`
  - `--disable-blink-features=AutomationControlled`
  - `excludeSwitches: ["enable-automation"]`
  - `--no-sandbox` by default
  - headless is commented out (`# options.add_argument('--headless=new')`), so Chrome runs headful.
  — [attendee bots/web_bot_adapter/web_bot_adapter.py (init_driver)](https://github.com/attendee-labs/attendee/blob/main/bots/web_bot_adapter/web_bot_adapter.py)
- Vexa's join browser args include `--use-fake-ui-for-media-stream`, `--use-file-for-fake-video-capture=/dev/null` (a blank fake camera), `--autoplay-policy=no-user-gesture-required`, `--disable-blink-features=AutomationControlled`, `--incognito`, `--disable-gpu` and `--in-process-gpu`. A code comment explains the autoplay flag: "Start AudioContexts in 'running', not 'suspended' — the capture taps remote participant audio via createMediaStreamSource; without this the worklet never fires and no PCM flows." — [vexa core/meetings/modules/join/src/browser-args.ts](https://github.com/Vexa-ai/vexa/blob/main/core/meetings/modules/join/src/browser-args.ts)
- A Vexa code comment records a CPU measurement dated 2026-04-27 (on Zoom Web, not Meet). Software WebGL and video decode in Chrome's GPU process ran at "~357% CPU". `--in-process-gpu` "drops per-bot demand from ~4.4 cores to ~115%". — [vexa browser-args.ts](https://github.com/Vexa-ai/vexa/blob/main/core/meetings/modules/join/src/browser-args.ts)

**Display and audio environment**
- Vexa's container entrypoint starts `Xvfb :99 -screen 0 1920x1080x24`, the fluxbox window manager, and PulseAudio with `--exit-idle-time=-1`. It then builds the virtual mic:
  - `pactl load-module module-null-sink sink_name=tts_sink`
  - `pactl load-module module-remap-source master=tts_sink.monitor source_name=virtual_mic`
  - `pactl set-default-source virtual_mic`
  
  Both are muted until the bot speaks. — [vexa core/meetings/services/bot/entrypoint.sh](https://github.com/Vexa-ai/vexa/blob/main/core/meetings/services/bot/entrypoint.sh)
- Vexa's speak path, per a code comment: production injects TTS "at the OS level, not via a page fake-mic: a PulseAudio chain `tts_sink → virtual_mic` is what Chromium captures as its microphone. The bot (a) unmutes the meeting-UI mic button (page.evaluate clicks the platform's mic control), (b) writes synthesized PCM to the tts_sink device (paplay) which feeds virtual_mic, then (c) re-mutes after a short tail." — [vexa core/meetings/services/bot/src/capture-bridge.ts](https://github.com/Vexa-ai/vexa/blob/main/core/meetings/services/bot/src/capture-bridge.ts)
- Vexa also has `avatar_set` / `avatar_reset` actions and a `defaultAvatarUrl` setting. I did not trace how these are rendered. — [vexa services/bot/src/contracts.ts](https://github.com/Vexa-ai/vexa/blob/main/core/meetings/services/bot/src/contracts.ts)
- Attendee's README warns: "Multiple bots running in the same Celery worker container share audio devices, so audio from separate meetings can bleed together." This is a known hazard of OS-level virtual audio devices. — [attendee README](https://github.com/attendee-labs/attendee)

**JS-level camera and mic injection (getUserMedia override)**
- Attendee's `BotOutputManager` saves the original `getUserMedia`, then replaces `navigator.mediaDevices.getUserMedia` (and `getDisplayMedia`) with an interceptor. The interceptor builds a new `MediaStream` from:
  - a clone of its own source video track (comment: "Clone from the source so app-level stop() doesn't kill our source"), and
  - an audio track from an `AudioContext` → `GainNode` → `MediaStreamDestination` graph.
  
  Optionally it first calls the real `getUserMedia` "just to trigger permissions" and then stops the real tracks. Its audio queue defaults to `sampleRate = 44100`, mono. — [attendee bots/web_bot_adapter/shared_chromedriver_payload.js](https://github.com/attendee-labs/attendee/blob/main/bots/web_bot_adapter/shared_chromedriver_payload.js)
- A comment in Attendee's Webex adapter confirms the design: "BotOutputManager (shared_chromedriver_payload.js) replaces getUserMedia with the bot's canvas and audio streams". — [attendee bots/webex_bot_adapter/webex_chromedriver_page.js](https://github.com/attendee-labs/attendee/blob/main/bots/webex_bot_adapter/webex_chromedriver_page.js)

**Capturing other participants' media**
- Attendee's Google Meet payload (2,851 lines) contains an `RTCInterceptor` that wraps the `window.RTCPeerConnection` constructor, plus an `RTCRtpReceiverInterceptor`. It uses `MediaStreamTrackProcessor` / `MediaStreamTrackGenerator` (WebRTC insertable streams / WebCodecs) on incoming audio and video tracks and a `WebSocketClient` to send data to the Python side. A comment notes: "We are no longer setting up per-frame MediaStreamTrackProcessor's because it taxes the CPU too much". It also has DOM-scraping managers for captions, chat, users and active-speaker start/stop. — [attendee bots/google_meet_bot_adapter/google_meet_chromedriver_payload.js](https://github.com/attendee-labs/attendee/blob/main/bots/google_meet_bot_adapter/google_meet_chromedriver_payload.js)
- Vexa taps remote participant audio with WebAudio `createMediaStreamSource` plus an AudioWorklet. Its in-page or extension path is "getUserMedia → AudioWorklet → 16 kHz PCM". — [vexa browser-args.ts](https://github.com/Vexa-ai/vexa/blob/main/core/meetings/modules/join/src/browser-args.ts); [vexa clients/extension/src/offscreen.ts](https://github.com/Vexa-ai/vexa/blob/main/clients/extension/src/offscreen.ts)
- ScreenApp's open-source meeting-bot (Playwright) is recording-only. It captures the meeting with `getDisplayMedia` plus `MediaRecorder`, uses ffmpeg screen recording for Teams, and runs under an `xvfb-run` wrapper. I found no output-media or avatar path. — [screenappai/meeting-bot src/tasks/RecordingTask.ts](https://github.com/screenappai/meeting-bot/blob/main/src/tasks/RecordingTask.ts)

**"Webpage as camera" in open source (Attendee voice agents)**
- Attendee "Voice Agents": you give a URL and Attendee will "Capture the audio and video output from the page", "Stream that audio and video into the meeting" and "Feed the meeting audio into the page as the 'microphone' input". The page must be public HTTPS, must request the mic immediately without a click (the container auto-grants it), and is loaded at 1280x720. Attendee links a Tavus photorealistic-avatar example page and a VAPI example. — [attendee docs/voice_agents.md](https://github.com/attendee-labs/attendee/blob/main/docs/voice_agents.md)
- Implementation: a separate "webpage streamer" Chrome loads the agent page. Its flags are:
  - `--use-fake-device-for-media-stream`
  - `--autoplay-policy=no-user-gesture-required`
  - `--enable-blink-features=WebCodecs,WebRTC-InsertableStreams,-AutomationControlled`
  
  A GStreamer pipeline captures that display and its audio. Video comes from `ximagesrc` at `framerate=15/1`, I420. Audio comes from `alsasrc` at `S16LE, channels=1, rate=16000`. Both are sent into the meeting bot's Chrome over WebRTC with `aiortc` (Python). In the other direction, the meeting audio goes to the agent page over a second, receive-only WebRTC connection (`/offer_meeting_audio`). The page's own `getUserMedia` is overridden to return that "virtual mic" track. — [attendee bots/webpage_streamer/webpage_streamer.py](https://github.com/attendee-labs/attendee/blob/main/bots/webpage_streamer/webpage_streamer.py); [attendee bots/webpage_streamer/webpage_streamer_payload.js](https://github.com/attendee-labs/attendee/blob/main/bots/webpage_streamer/webpage_streamer_payload.js)
- Attendee also offers raw bidirectional audio over WebSocket. You receive base64 16-bit mono PCM at 8000, 16000 or 24000 Hz (default 16000), and the bot plays audio you send as `realtime_audio.bot_output`. The docs advise 24000 for the OpenAI Realtime API and 16000 for Deepgram's voice agent. — [attendee docs/realtime_audio.md](https://github.com/attendee-labs/attendee/blob/main/docs/realtime_audio.md)

### Inferences
- There are two main ways to inject media.
  - **JS `getUserMedia` override** (Attendee). It gives frame-accurate control: canvas or video tracks and WebAudio tracks, with no OS devices to share between bots. The catch is that Meet runs its own code in the same page and could in principle detect or work around the override.
  - **OS-level virtual devices** (Vexa: PulseAudio null-sink/remap-source; v4l2loopback is the video equivalent, though neither repo I read uses it). These are invisible to page JS but need per-container device isolation to avoid audio bleeding between bots.
- `--use-fake-device-for-media-stream` alone only provides Chrome's synthetic test pattern and beep. With `--use-file-for-fake-video-capture` / `--use-file-for-fake-audio-capture` it can play a fixed Y4M/MJPEG or WAV file. That suits a static or looping file, not live generated avatar video, so live bots add a getUserMedia override or virtual device on top. This is inference from the flag set the repos use: Vexa points the fake video file at `/dev/null`, and Vexa's voice-note test uses `--use-file-for-fake-audio-capture=<wav>` ([vexa eval browser.mjs](https://github.com/Vexa-ai/vexa/blob/main/core/meetings/eval/voice-note-e2e/browser.mjs)).
- Bots run headful under Xvfb, not `--headless`. The likely reasons are that Meet's UI and media stack behave more normally and that headless is easier to fingerprint (see Q7).

### Gaps
- I did not read MeetingBaaS's open-source code or vexa's full avatar rendering path. I found no repo that uses v4l2loopback for Meet.
- I could not confirm whether Meet's web client currently detects `getUserMedia` overrides.

---

## Q3. Approach 2: meeting-bot APIs (Recall.ai Output Media, Attendee, Meeting BaaS, Skribby, Nylas) and their latency

### Takeaway
Recall.ai's Output Media is the most fully documented commercial path. You point `output_media.camera` at either:
- a webpage (rendered in the bot's Chrome at 1280x720, streamed as camera at 15 fps, audio converted to mono 16 kHz), or
- a LiveKit or Pipecat agent connected directly over WebRTC.

The page or agent gets the mixed meeting audio as its "microphone". Recall states only that its own audio pipeline adds "tens of milliseconds". End-to-end latency is dominated by STT/LLM/TTS and avatar rendering. Attendee (open source) offers the same webpage-as-camera model.

### Cited Findings
**Recall.ai Output Media: API**
- Create a bot with `POST /api/v1/bot/` and include:
  - `meeting_url`, `bot_name`
  - `variant` per platform, e.g. `google_meet: "web_4_core"`
  - `output_media.camera.kind: "webpage"`
  - `output_media.camera.config.url: <public URL>`
  
  The bot "automatically grants microphone permissions". Your page calls `navigator.mediaDevices.getUserMedia({ audio: true })` to get meeting audio and can read samples with `MediaStreamTrackProcessor` (`AudioData`). Audio the page plays goes to the meeting. A real-time transcript WebSocket is also available inside the bot at `wss://meeting-data.bot.recall.ai/api/v1/transcript`. — [Recall: build a custom meeting agent](https://docs.recall.ai/docs/meeting-agents-build-a-custom-meeting-agent.md)
- Separate endpoints exist for output media, output video, output audio and output screenshare (`bot_output_media_create`, `bot_output_video_create`, `bot_output_audio_create`, `bot_output_screenshare_create`). — [Recall llms.txt index](https://docs.recall.ai/llms.txt)

**Recall.ai Output Media: media specs**
- Browser viewport is 1280x720 px. Output video is "1280x720 px at 15 fps, for both camera and screenshare, on every variant". The page's audio is converted to "Mono, 16 kHz" before entering the meeting. — [Recall: share and control an agent's webpage](https://docs.recall.ai/docs/meeting-agents-share-and-control-an-agents-webpage-via-camera-or-screenshare.md)
- Bot variants:

  | Variant | CPU | RAM | WebGL |
  |---|---|---|---|
  | `web` (default) | 250 millicores | 750 MB | No |
  | `web_4_core` | 2250 millicores | 5250 MB | No |
  | `web_gpu` | 6000 millicores | 13250 MB | Yes |

  Choppy audio or video usually means a CPU shortfall. — [Recall: share and control an agent's webpage](https://docs.recall.ai/docs/meeting-agents-share-and-control-an-agents-webpage-via-camera-or-screenshare.md); [Recall Meeting Agents FAQ](https://docs.recall.ai/docs/meeting-agents-faq.md)
- Other limits:
  - With webpage output, the page is always the camera, and the camera can't be turned off while it runs.
  - Audio-only webpage output is not supported (use a placeholder or black frame).
  - Only `url` is accepted in `config`.
  - localhost is blocked, so use a tunnel such as ngrok.
  - Remote Chrome DevTools are available through Bot Explorer while the bot is in a call.
  
  — [Recall: share and control an agent's webpage](https://docs.recall.ai/docs/meeting-agents-share-and-control-an-agents-webpage-via-camera-or-screenshare.md)

**Recall.ai Output Media: latency and audio routing**
- Latency: bot audio pipeline latency "should be minimal (in the tens of milliseconds)". Total response time also includes audio transport, STT, model processing and speech generation. — [Recall Meeting Agents FAQ](https://docs.recall.ai/docs/meeting-agents-faq.md)
- In the page, `getUserMedia()` gives *mixed* meeting audio. Per-participant audio goes to a WebSocket configured with `recording_config.audio_separate_raw`. "Automatic Video Output" works only when the agent uses `output_media.audio` alone. Bot video or screenshare may not appear in Recall's recordings. — [Recall Meeting Agents FAQ](https://docs.recall.ai/docs/meeting-agents-faq.md)

**Recall.ai direct WebRTC integrations (no webpage)**
- Pipecat:
  - The Pipecat agent uses `SmallWebRTCTransport`.
  - With Pipecat Cloud, Recall "selects the WebRTC transport and starts the session without creating a Daily room". Self-hosted agents give a SmallWebRTC offer URL (e.g. `https://…/api/offer`).
  - Recall sends the agent mixed meeting audio and plays its replies into the meeting. Agent video goes under `output_media.camera` or `output_media.screenshare` with `kind: pipecat`.
  - When `output_media.audio` is set, "the meeting audio mix goes only to that audio source". Participant video is not sent to Pipecat.
  - Recall recommends `web_4_core`.
  
  — [Recall + Pipecat](https://docs.recall.ai/docs/meeting-agents-pipecat.md)
- LiveKit (post dated 2026-11-19): set `output_media.camera.kind: "livekit"`. "Recall.ai joins the meeting and connects its audio and the agent's media to a LiveKit room." "The bot can receive media directly from LiveKit", so the avatar video needs no webpage. Screenshare still uses `kind: webpage`. The example avatar is Runway (Characters). Recall puts the bot ID and region URL in LiveKit job metadata so the agent can call Recall APIs for chat, screenshare and leave. No latency figures are given. — [LiveKit blog](https://livekit.com/blog/bring-livekit-agents-into-zoom-google-meet-and-microsoft-teams-with-recall-ai)
- Recall also lists direct guides for OpenAI, ElevenLabs and Phonic. — [Recall llms.txt index](https://docs.recall.ai/llms.txt)

**Attendee (open-source API)**
- `voice_agent_settings.url` (camera) or `screenshare_url` loads a webpage whose audio and video become the bot's camera and mic, with meeting audio fed back in as its mic. Raw WebSocket audio input and output is also available at 8, 16 or 24 kHz PCM. Mechanics are in Q2. — [attendee docs/voice_agents.md](https://github.com/attendee-labs/attendee/blob/main/docs/voice_agents.md); [attendee docs/realtime_audio.md](https://github.com/attendee-labs/attendee/blob/main/docs/realtime_audio.md)

**Other providers (thin evidence)**
- Telnyx's meeting bot has session actions for speak, stop-speaking and chat. They return 202 Accepted and complete asynchronously. — [Telnyx meeting interact docs](https://developers.telnyx.com/docs/meeting/interact) (seen only as a search-result summary, not fetched)
- MeetStream advertises "AI Voice Agents for Zoom, Meet and Teams". — [meetstream.ai/voice-agents](https://meetstream.ai/voice-agents) (search result only, not read)
- The only latency numbers I found for an avatar in a meeting are anecdotal: a personal Substack says avatar rendering adds about 0.5–2 s, with total latency about 1–3+ s. — [trilogyai Substack](https://trilogyai.substack.com/p/deep-dive-building-a-meeting-copilot) (seen as a search snippet only; treat as unverified)

### Inferences
- Recall's webpage mode is effectively the same design as Attendee's: an agent page in one Chrome, captured and re-published as camera and mic by the meeting-bot Chrome. The direct LiveKit and Pipecat modes skip the page-render-and-screen-capture step, which should remove a capture and re-encode hop (inference; no measured numbers).
- 15 fps at 720p is a hard ceiling for webpage-rendered avatars on Recall. Lip-sync smoothness is limited by that and by Meet's own simulcast and bandwidth adaptation.

### Gaps
- I found no measured end-to-end avatar-in-Meet latency from Recall, LiveKit or Pipecat. A Recall competitor page reportedly mentions a 2026 video-latency benchmark, but its numbers did not surface.
- Not researched: Meeting BaaS, Skribby and Nylas Notetaker output-media or "speaking bot" capabilities. Their docs did not appear in search and I ran out of budget.

---

## Q4. Approach 3: official Google APIs (Meet REST API, Meet Media API, Add-ons, Bots on Demand)

### Takeaway
Google offers no supported way for a third-party app to join a Meet call as a participant that *sends* camera or mic media. The Meet Media API only *consumes* streams. It never left Developer Preview and is being shut down: deprecated 2026-10-28, endpoints off on 2027-01-15. The REST API covers metadata (spaces, members, artifacts, smart notes) and phone/SIP access info. "Bots on Demand" is an allowlisted load-testing tool. So every AI avatar in Meet today is an unofficial browser-automation bot.

### Cited Findings
**Meet Media API status and shutdown**
- Release notes:
  - Feb 24, 2025: "The Google Meet Media API is now available as part of the Developer Preview Program."
  - Oct 28, 2026: "we have decided to wind down the Google Meet Media API and permanently turn down its endpoints on January 15, 2027."
  - There is no GA entry.
  
  — [Google Meet REST API release notes](https://developers.google.com/workspace/meet/release-notes?hl=en)
- Existing Developer Preview participants keep credentials and staging environments until that date. — [Google Meet release notes (via search summary)](https://developers.google.com/workspace/meet/release-notes?hl=en)
- As of 2026-12-03 the Media API overview and get-started pages return HTTP 404 (`/workspace/meet/media-api/guides/overview`, `/meet/media-api/guides/overview`, `/workspace/meet/media-api/guides/get-started`). — fetch attempts on those URLs, 2026-12-03

**Meet Media API capabilities and requirements**
- Google's docs (as quoted in search results) describe apps that "consume video streams, consume audio streams, and consume participant metadata". I found no documented way to publish media. — [Meet Media API overview (search snippet)](https://developers.google.com/meet/media-api/guides/overview)
- Recall's analysis (published 2025-07-16, updated 2026-11-12):
  - Three audio streams are created automatically. Clients can request up to 3 video streams.
  - Codecs: AV1, VP8 or VP9 for video; Opus for audio ("required and expected").
  - "**all** participants must be in the developer preview program".
  - "Host or co-host must approve app access in-meeting", and revoking consent ends the session.
  - Meetings with client-side encryption or watermarking are "automatically rejected".
  - It does not describe any way to send media.
  
  — [Recall blog: What is the Google Meet Media API](https://www.recall.ai/blog/what-is-the-google-meet-media-api)
- When a meeting has more participants than the virtual-stream cap, Meet sends the "most relevant" participants' streams (screen sharing, recent speakers). All Media API scopes are "restricted". — [Meet Media API docs (search snippets)](https://developers.google.com/workspace/meet/media-api/guides/get-started)

**Meet REST API: phone and SIP access**
- Developer Preview Nov 20, 2025, GA Apr 16, 2026: `phoneAccess` and `gatewaySipAccess` "can now be used to identify and join a meeting space". Other 2025–26 REST changes:
  - moderation settings (GA Apr 29, 2025)
  - smart-notes get/list and events (GA Apr 2, 2026)
  - `spaces.members` GA (Sep 11, 2026)
  - AIP-193 error details (Nov 30, 2026)
  
  — [Google Meet REST API release notes](https://developers.google.com/workspace/meet/release-notes?hl=en)

**Meet Add-ons SDK**
- The only 2025–26 entry: Jan 30, 2025 (Early Access Preview), Android add-ons gained a new meeting status. — [Google Meet release notes](https://developers.google.com/workspace/meet/release-notes?hl=en)

**Bots on Demand**
- "Add media bots to Google Meet meetings" describes a Bots on Demand API that creates meetings with automated participants that "play looping video". It is meant for generating traffic to test devices and browsers, and "Only allowlisted vendors may access the Bots on Demand API." — [developers.google.com/bots-on-demand](https://developers.google.com/bots-on-demand)

### Inferences
- `phoneAccess` / `gatewaySipAccess` give a sanctioned way to *find* dial-in or SIP details. An AI voice agent could dial in by PSTN or SIP and speak, but would show up as a phone participant with no video face. For an avatar product this is at most an audio fallback. (Inference; I did not read the `gatewaySipAccess` field docs to see who can use the SIP gateway.)
- The Media API's design (all participants enrolled, host consent, receive-only, max 3 audio streams) never fit a "live AI participant with a face". With its shutdown on 2027-01-15, browser bots are the only general path for both receiving and sending media.
- Meet Add-ons run as embedded web panels or stage apps for co-activities inside each user's client. From what I know (not verified this session), they cannot publish a camera or mic tile as a separate participant.

### Gaps
- I couldn't fetch the live Media API reference pages (404). Capability details come from Google's release notes, search snippets of Google docs, and Recall's secondary analysis.
- I found no Google statement on what will replace the Media API, if anything.
- I did not research Workspace Marketplace review rules for Meet add-ons.

---

## Q5. How avatar vendors (Tavus, HeyGen, Pickle, Anam, Simli, Beyond Presence, Runway…) get into Meet

### Takeaway
Avatar vendors either (a) run their own meeting-bot service that joins as a guest or by calendar invite and uses the avatar stream as the bot camera (Tavus PALs, Beyond Presence), or (b) act as the avatar renderer behind a meeting-bot API (Simli or Tavus behind Recall or Attendee webpage mode, Runway behind LiveKit + Recall). None publish their internal Meet join mechanics.

### Cited Findings
- **Beyond Presence:**
  - The agent "joins the Google Meet call as a participant and shows its avatar as its camera feed".
  - It "joins as a guest from outside your organization, so someone in the call usually has to click **Admit**".
  - The meeting "must already be running when you click Send Agent". It only listens to audio and does not read Meet chat. Only `meet.google.com` links are accepted.
  - "Group Call" mode makes it respond only to activation keywords. The feature is beta, on paid plans.
  - The underlying tech (Recall, LiveKit and so on) is not stated.
  
  — [Beyond Presence: Google Meet integration](https://beyondpresence.mintlify.app/integrations/meetings/google-meet)
- **Tavus PALs:** an invitable email address on the calendar event; joins about 1 minute before start; "participates with its face's likeness and voice". Current docs say "PALs can join Google Meet, Zoom, and Microsoft Teams calls". The join mechanism (guest or signed-in, vendor) is not stated. — [Tavus PAL meetings](https://docs.tavus.io/sections/conversational-video-interface/pal/meetings.md). A search-result summary of what looks like an older version said Zoom and Teams were "coming soon". Conflict: the current fetched doc lists all three.
- **Tavus via Attendee:** Attendee hosts a Tavus "photorealistic avatar" voice-agent example page that is loaded as the bot's camera webpage. — [attendee docs/voice_agents.md](https://github.com/attendee-labs/attendee/blob/main/docs/voice_agents.md)
- **Tavus and Daily:** Tavus CVI runs on Daily WebRTC rooms. Its FAQ says you don't need your own Daily account, and Pipecat's Tavus transport connects the Pipecat bot to a Daily room with the Tavus avatar. — [Tavus FAQ](https://docs.tavus.io/sections/conversational-video-interface/faq); [Pipecat Tavus transport](https://docs.pipecat.ai/api-reference/server/services/transport/tavus.md) (both seen through a search summary, not fetched)
- **Simli via Pipecat + Recall:** Recall's open-source meeting-agent tutorial routes meeting audio into Pipecat and sends speech and Simli avatar video back into the call. — [Recall blog: open-source meeting agent](https://www.recall.ai/blog/how-to-build-an-open-source-meeting-agent) (search summary)
- **Runway via LiveKit + Recall:** `output_media.camera.kind: livekit` with a Runway Characters avatar (2026-11-19). — [LiveKit blog](https://livekit.com/blog/bring-livekit-agents-into-zoom-google-meet-and-microsoft-teams-with-recall-ai)
- **MeetTwins** (beta, The Register, 2026-09-30): a third-party Meet "digital twin" that uses Sarvam models and an optional Simli avatar. It labels itself as AI in the call, announces this when it first speaks, and leaves if anyone types "/stop" in chat. — [The Register](https://theregister.com/ai-and-ml/2026/09/30/show-colleagues-how-much-you-care-by-sending-an-ai-avatar-to-your-google-meet-call/5300205)
- **Aivah** describes an AI employee that joins Meet as a guest with a chosen display name, a face from a character library and a chosen voice, and answers when addressed by name. — [aivah.ai blog](https://www.aivah.ai/blog/can-ai-join-zoom-teams-google-meet) (search summary only)

### Inferences
- Avatar generation (Tavus, Simli, Runway, Anam, HeyGen LiveAvatar and others) is usually delivered as a WebRTC stream, often through Daily or LiveKit rooms. The meeting-bot layer then subscribes to that stream and republishes it as its Meet camera. That costs an extra WebRTC hop plus a decode and re-encode in the bot's Chrome.
- I found no Meet-specific docs from HeyGen, Pickle or Anam in this session. Pickle is a personal "lip-synced avatar of you" product that may use a virtual camera on the user's own machine rather than a bot (unverified).

### Gaps
- Not found: HeyGen, Pickle, Anam or Simli first-party "join Google Meet" docs; whether Tavus PALs or Beyond Presence use Recall or an in-house bot.

---

## Q6. Bridging media between the AI pipeline (LiveKit, Daily, Pipecat) and the browser bot: sample rates, echo, encoding, A/V sync, added latency

### Takeaway
The usual bridge looks like this:

**Meet SFU ⇄ bot Chrome (WebRTC, Opus + VP8/VP9/AV1) ⇄ bridge ⇄ AI pipeline**

The bridge is one of:
- a WebRTC peer such as SmallWebRTC, a LiveKit room, aiortc or Daily,
- a WebSocket carrying 16-bit PCM, or
- an agent webpage that is screen-captured.

The common audio formats are 16 kHz mono PCM (Recall's output and Attendee's capture) and 24 kHz for the OpenAI Realtime API. Video is capped around 720p and 15 fps. Each extra hop adds encode, jitter-buffer and capture delay.

### Cited Findings
- **Recall:** webpage audio becomes mono 16 kHz, video becomes 1280x720 at 15 fps, and its audio pipeline adds "tens of milliseconds". — [Recall webpage guide](https://docs.recall.ai/docs/meeting-agents-share-and-control-an-agents-webpage-via-camera-or-screenshare.md); [Recall FAQ](https://docs.recall.ai/docs/meeting-agents-faq.md)
- **Recall + Pipecat:** uses Pipecat's `SmallWebRTCTransport` (peer-to-peer WebRTC; no Daily room on Pipecat Cloud). The meeting mix goes only to the `output_media.audio` source when set. — [Recall + Pipecat](https://docs.recall.ai/docs/meeting-agents-pipecat.md)
- **Recall + LiveKit:** the bot joins a LiveKit room and exchanges audio and avatar video with the agent there. — [LiveKit blog](https://livekit.com/blog/bring-livekit-agents-into-zoom-google-meet-and-microsoft-teams-with-recall-ai)
- **Attendee webpage streamer:**
  - GStreamer `ximagesrc` 15 fps I420, with leaky queues and `drop=true` appsinks to bound latency.
  - `alsasrc` S16LE mono 16 kHz, sent to the meeting bot over aiortc WebRTC.
  - Meeting audio goes back to the agent page over a receive-only WebRTC peer.
  - The page's `getUserMedia` is overridden to return that track.
  
  — [attendee webpage_streamer.py](https://github.com/attendee-labs/attendee/blob/main/bots/webpage_streamer/webpage_streamer.py); [attendee webpage_streamer_payload.js](https://github.com/attendee-labs/attendee/blob/main/bots/webpage_streamer/webpage_streamer_payload.js)
- **Attendee WebSocket audio:** 8, 16 or 24 kHz, 16-bit mono PCM, base64, with `timestamp_ms` on received chunks. Use 24 kHz to match the OpenAI Realtime API and 16 kHz for Deepgram. — [attendee docs/realtime_audio.md](https://github.com/attendee-labs/attendee/blob/main/docs/realtime_audio.md)
- **Meet codecs** (per the Media API analysis): video AV1/VP8/VP9, audio Opus. — [Recall blog: Meet Media API](https://www.recall.ai/blog/what-is-the-google-meet-media-api)
- **Echo:**
  - Recall's FAQ says nothing about echo cancellation. Selective responding (only when addressed) is left to the agent's instructions, e.g. Gemini Live "proactive audio". — [Recall FAQ](https://docs.recall.ai/docs/meeting-agents-faq.md)
  - Beyond Presence uses activation keywords in "Group Call" mode. — [Beyond Presence](https://beyondpresence.mintlify.app/integrations/meetings/google-meet)
- **CPU:** Recall attributes choppy audio or video to CPU starvation and recommends `web_4_core`. Vexa measured software WebGL and video decode at up to ~4.4 cores per bot before `--in-process-gpu` (Zoom Web, 2026-04-27). — [Recall FAQ](https://docs.recall.ai/docs/meeting-agents-faq.md); [vexa browser-args.ts](https://github.com/Vexa-ai/vexa/blob/main/core/meetings/modules/join/src/browser-args.ts)
- **Anecdotal end-to-end figures:** about 0.5–2 s added by the avatar, about 1–3+ s total. — [trilogyai Substack](https://trilogyai.substack.com/p/deep-dive-building-a-meeting-copilot) (search snippet only; unverified)

### Inferences
- **Latency stack** (inference, no measured source):
  1. Meet SFU → bot Chrome: jitter buffer plus Opus decode, tens of ms.
  2. Bot → AI pipeline: a WebRTC or WebSocket hop.
  3. VAD, end-of-turn detection, STT, LLM and TTS, or a speech-to-speech model. This usually dominates.
  4. Avatar render, then encode to WebRTC.
  5. In webpage mode: screen capture (15 fps adds up to about 67 ms frame quantisation) and a re-encode.
  6. Bot Chrome → Meet SFU → viewers' jitter buffers.
  
  Direct WebRTC integrations (LiveKit, Pipecat kinds) remove step 5.
- **Echo or self-hearing:** an SFU normally does not send a participant its own stream, so the bot's mixed input should exclude its own voice. Barge-in and false triggers come mainly from other people's speakers and from multiple humans talking. Synthetic tracks injected through `getUserMedia` overrides or MediaStreamDestination are not real capture devices, so browser AEC/NS/AGC likely do not apply to the outgoing TTS. I have not verified this for Meet.
- **A/V sync:** when the avatar provider ships audio and lip-synced video together in one WebRTC stream (LiveKit or Daily), keeping them as one stream into the bot preserves sync. Splitting audio (WebSocket PCM) from video (webpage capture) risks drift, because 16 kHz downsampling and 15 fps capture add different delays.

### Gaps
- Found nowhere: measured per-hop numbers, guidance on Meet-specific echo cancellation for bots, and Meet's actual upstream simulcast and bitrate for bot cameras.

---

## Q7. Reliability and policy: anti-bot detection, accounts, lobby, Workspace restrictions, ToS, consent and AI disclosure

### Takeaway
The main operational risks are:
- **Admission:** anonymous guests must knock and be admitted. They are rejected outright if knocking is disabled, if the meeting requires sign-in, or if access is Restricted/Trusted.
- **Detection:** Google blocks some bot names and behaviours. Bots use anti-automation Chrome flags, stealth plugins and human-like mouse motion.
- **Account limits:** about 50 concurrent sessions per Google account.

Signed-in Workspace bot accounts that are on the calendar invite skip the lobby. In the EU, AI Act Art. 50(1) has required since 2026-08-02 that people be told they are talking to an AI. Recording-consent law is a separate issue.

### Cited Findings
**Recall.ai's Google Meet FAQ: admission and accounts**
- Guest vs signed-in:
  - Bots join anonymously by default. `google_meet.login_required: true` forces authenticated joins.
  - Signed-in bots take the Google account's display name and avatar, which overrides `bot_name`.
  - Anonymous bots show an initial in a coloured circle, and Google may warn that the "participant may not be who they claim to be".
- Lobby:
  - A signed-in bot whose email is on the invite can "skip the waiting room".
  - Only hosts, or by default users in the host's organisation, can admit people.
  - If "Anyone with the meeting link can ask to join" is unchecked, anonymous participants and anyone not on the invite are "automatically declined" (`google_meet_bot_blocked`).
  - Sign-in-required meetings fail with `google_meet_sign_in_missing_login_credentials`. Knocking-disabled meetings fail with `google_meet_knocking_disabled`.
- Account limit: about 50 concurrent logins per Google account (Recall starts its buffer at 30). Running out gives `google_meet_login_not_available`.
- Detection: Google uses "detection metrics"; bot names with trigger words such as profanity get blocked.
- Other: bots can't raise hands; "End meeting for everyone" removes bots even from the waiting room.

— [Recall Google Meet FAQ](https://docs.recall.ai/docs/google-meet-faq.md)

**Attendee: signed-in bots and anti-detection**
- Attendee's signed-in Meet bots use a dedicated paid Google Workspace account on a domain you own. The Attendee server is set up as a legacy SAML SSO IdP for that account ("more reliable than a username and password flow"). Signed-in bots avoid "the 'Unverified' labels that some meeting platforms add for anonymous users" and can join meetings that ban anonymous users, at the cost of slightly slower joins and setup work. — [attendee docs/signed_in_bots.md](https://github.com/attendee-labs/attendee/blob/main/docs/signed_in_bots.md)
- Attendee's Google Meet adapter includes a `MocapManager` that generates human-like mouse paths ("Fitts-law style", "minimum-jerk reaching trajectory", "damped point mass"). The code says it is "intentionally not an anti-detection guarantee" but produces "smooth, varied, human-like UI automation". Older versions replayed captured mocap files (`join_mocap_720p_*.json`, `join_mocap_1080p_*.json`). — [attendee bots/google_meet_bot_adapter/mocap_manager.py](https://github.com/attendee-labs/attendee/blob/main/bots/google_meet_bot_adapter/mocap_manager.py)

**Vexa: anti-detection**
- Vexa's remote browser registers `puppeteer-extra-plugin-stealth` through playwright-extra ("Anti-detection: register the stealth evasions ONCE…"). Its Kubernetes config has a dedicated "stealth" node pool and priority classes. — [vexa remote-browser/src/browser.ts](https://github.com/Vexa-ai/vexa/blob/main/core/meetings/modules/remote-browser/src/browser.ts); [vexa core/runtime/tests/test_pod_scheduling.py](https://github.com/Vexa-ai/vexa/blob/main/core/runtime/tests/test_pod_scheduling.py)

**Google's controls**
- Google's admin help ("External apps are recording Meet meetings", last updated 2026-12-02):
  - Chrome Enterprise admins can block domains of third-party recording apps and restrict recording apps and extensions.
  - Admins can block third-party apps' API access.
  - Hosts can set access to Restricted so "anyone who hasn't been invited must ask to join", and admins can make this the org default.
  - "If you see a third-party app in a meeting, you can remove it like any other participant."
  
  — [Google Workspace Admin Help](https://knowledge.workspace.google.com/admin/support/troubleshooting/external-apps-are-recording-meet-meetings?hl=en)
- June 12, 2025: hosts can control who may knock by unchecking "Anyone with the meeting link can ask to join". This is available when access is Trusted or Restricted, with extended rollout. — [Workspace Updates blog](https://workspaceupdates.googleblog.com/2025/06/google-meet-host-management-control-for-asking-to-join-a-meeting.html)
- Google's security page says only users on the calendar invite can enter without an explicit request. — [Google Meet security & privacy](https://support.google.com/meet/answer/9852160?hl=en) (search snippet)
- **Unverified claim:** some blogs say that since March 2026 Google Meet flags third-party notetaker bots as a "potential risk" and denies them by default. I could not find this in Google's documentation. A DEV Community article says Google's docs list no admin setting that filters third-party bots. — [aimeetingassistantreviews.com](https://www.aimeetingassistantreviews.com/blog/best-ai-notetaker-google-meet-2026/) (claim); [DEV Community](https://dev.to/julianebova/how-to-block-ai-notetakers-from-your-meetings-zoom-teams-meet-4037) (counter-claim). Treat as unconfirmed.

**AI disclosure**
- EU AI Act Article 50(1) requires that people be told they are interacting with an AI system. It became applicable and enforceable on 2 August 2026. The Digital Omnibus (published 24 July 2026 per Cuatrecasas) did not delay 50(1), 50(3) or 50(4). It only gave pre-existing generative systems until 2 December 2026 for the 50(2) marking duty. Fines for Art. 50 failures reach €15M or 3% of global turnover. — [Goodwin, Aug 2026](https://www.goodwinlaw.com/en/insights/publications/2026/08/alerts-technology-dpc-eu-ai-act-transparency-obligations-now-in-force); [Ropes & Gray, Aug 2026](https://www.ropesgray.com/en/insights/viewpoints/2026/08/102nfqm/you-talkin-to-me-operationalising-the-eu-ai-acts-transparency-obligations) (law-firm commentary, not the Official Journal text)
- Example of voluntary disclosure: MeetTwins labels its bot as AI in the call, announces that on first speaking, and supports "/stop". — [The Register, 2026-09-30](https://theregister.com/ai-and-ml/2026/09/30/show-colleagues-how-much-you-care-by-sending-an-ai-avatar-to-your-google-meet-call/5300205)

### Inferences
- The most reliable setup for a calendar-invited avatar like Artie is a dedicated signed-in Workspace identity per agent, or a pool of them. Put it on the invite so it skips the lobby, gets a real name and photo, and avoids the "unverified" warning. Spread load across accounts to stay under about 50 concurrent sessions each.
- Anonymous-guest avatars (e.g. Beyond Presence) depend on a human clicking Admit. They fail in orgs that use Restricted access, disable knocking or require sign-in.
- Under the EU AI Act, a photorealistic, emotive "AI human" probably needs clear AI disclosure, such as a display-name suffix, a spoken intro or an on-video label. Its realistic face and voice may also bring in the Art. 50(4) deepfake disclosure rules. That is a legal question for counsel.
- Recording or transcribing participants' audio also triggers two-party-consent wiretap laws in some US states and GDPR lawful-basis rules. I did not research this here.

### Gaps
- Not found: Google's Meet ToS or Acceptable Use text on automated or bot participants; any primary Google source on bot-detection mechanisms or account-ban rates; captcha behaviour during bot sign-in; a Google-native "AI participant" label for third-party bots; US state recording-consent specifics. All were outside the remaining budget or had no primary source.
