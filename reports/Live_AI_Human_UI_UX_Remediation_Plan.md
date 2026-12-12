# Live AI Human — Phase-Wise UI/UX & Accessibility Remediation Plan

**Target App:** `web/` (`http://localhost:5173`) + `services/control_api/app.py` (`http://127.0.0.1:8004`)  
**Scope:** End-to-end UI, interaction flow, UX writing, responsive mobile layout, and WCAG 2.2 AA compliance across local **$0 GPU** development before final RunPod verification.

---

## Measured Baseline & Goals

| Check / Baseline Metric | Current Observed Value | Target After Phase 1–4 |
| :--- | :--- | :--- |
| Dark-Mode Primary Button Contrast (`#fff` on `#5b9dff`) | **2.72:1** (Fail `< 4.5:1`) | **≥ 4.5:1** (`#071327` ink on `#5b9dff`, 6.82:1, or `#1d4ed8` fill, 6.70:1) |
| Dark-Mode Danger Button Contrast (`#fff` on `#ef4444`) | **3.76:1** (Fail `< 4.5:1`) | **≥ 6.4:1** (`#b91c1c` fill with `#ffffff` text) |
| Interactive Control Borders (`1.4.11`) | **1.38:1** light / **1.36:1** dark (Fail `< 3.0:1`) | **≥ 3.2:1** (`--control-border` separated from hairline `--border`) |
| Twin Clip Review After Recording | `#090b10` black void (`srcObject = null`) | Instant playable video + audio review before upload |
| Auth Unlock & Duplicate Twin Handling | Silent `401` swallow; `409` after 30s upload | Visible unlock banner; duplicate slug check on blur |
| GPU Cost During UI/UX Work | **$0/hr** (local Mac Vite + Control API) | **$0/hr** through Phases 0–4; GPU used only in Phase 5 |

---

## Phase 0 — Zero-GPU Local Preview & Visual Verification Harness

**Goal:** Enable 100% of UI, layout, Twin Studio, and call-stage iteration locally on macOS without spending GPU credits.

1. **Local Server Mode (`0 GPU`):**
   - Run `services.control_api.app` on `127.0.0.1:8004` (`CONTROL_API_TOKEN=local-ui-dev`) alongside `npm --prefix web run dev` (`http://localhost:5173`).
2. **Add `?demo=1` Call-Stage Loopback Mode (`web/src/main.js`):**
   - Provide a client-only mock video/audio canvas preview when `?demo=1` is passed in the URL so active call-stage states (`Connecting...` → `Connected` → `Live`, `.call-dock` buttons, active speaker ring, and captions) can be inspected visually in Chrome/Safari without LiveKit Cloud or GPU workers.
3. **Unblock Live Browser Verification:**
   - Enable macOS **Files & Folders** access to Google Chrome (or run local Playwright headless Chromium against `http://localhost:5173`) to capture desktop (`1280×800`), tablet (`768×1024`), and mobile (`390×844`) checks in both light and dark color schemes.

**Exit Criteria:** Both themes and desktop/mobile breakpoints inspectable locally at $0 GPU cost.

---

## Phase 1 — Critical WCAG 2.2 AA Contrast & Flow Blockers (Now: Week 1)

**Goal:** Fix all Critical (🔴) accessibility failures and blocking dead-ends.

### 1A. Color Token & Interactive Contrast Fixes (`web/src/styles.css`)
- **Primary CTA tokens:** Introduce explicit surface-pair tokens (`--btn-primary-bg`, `--btn-primary-fg`) so dark mode uses dark ink (`#071327` on `#5b9dff`, **6.82:1**) or deep blue fill (`#1d4ed8` with `#ffffff`, **6.70:1**) instead of `#ffffff` on `#5b9dff` (`2.72:1`).
- **Danger CTA tokens:** Normalize `.btn-danger` dark-mode background to `#b91c1c` (**6.47:1** with `#ffffff`).
- **Control Borders (`WCAG 1.4.11`):** Keep `--border` for subtle structural dividers (`1px` card outlines) and introduce `--control-border` (`#6b7280` light / `#7c8596` dark, **≥ 3.2:1**) on `input`, `select`, `.btn-secondary`, checkboxes, and `.phase-pill`.
- **Interactive & Disabled States:** Add clear `:hover` and `:active` feedback (with `@media (prefers-reduced-motion: no-preference)`) and distinct readable `--btn-disabled-bg` / `--btn-disabled-fg` tokens instead of shrinking opacity to `0.5`.

### 1B. Instant Twin Recording Playback Review (`web/src/twin_studio.js`)
- In `activeRecorder.onstop`: keep `#recorder-preview` populated via `URL.createObjectURL(recordedBlob)`, set `previewVideo.controls = true`, unmute playback during preview (`previewVideo.muted = false`), and safely revoke the previous Object URL inside `resetStudioState()` / `startRecBtn` so the user can watch & hear their clip before uploading.

### 1C. Visible Auth Unlock & Upfront Duplicate Check (`web/src/main.js`, `web/src/twin_studio.js`)
- Store normalized fetched twin metadata (`knownTwins`) in `main.js`.
- When `GET /api/twins` returns `401` or `503`: instead of silently returning, display an actionable status banner above `#twin-select` (`"Enter your Access Key above to load your saved twins."` or `"Server access key not configured."`).
- Pass `getKnownTwinIds()` into `initTwinStudio()` so typing an existing twin name (like `Kapil` or `Mohan-Sharma`) flags `setCustomValidity` immediately on `blur` / before recording instead of failing with HTTP `409` after a 30-second video upload.

**Exit Criteria:** 0 contrast failures across light/dark themes (`>= 4.5:1` text, `>= 3.0:1` UI boundaries); 100% playback verification before twin upload; 0 silent `401` swallows.

---

## Phase 2 — Accessibility Mechanics, Form Ergonomics & Mobile Polish (Now: Week 1–2)

**Goal:** Eliminate High/Medium keyboard, form, microcopy, and mobile layout friction.

### 2A. WAI-ARIA Tablist & Target Sizing (`web/index.html`, `web/src/main.js`, `web/src/styles.css`)
- Implement full roving `tabindex` (`0` on active tab, `-1` on inactive tab) in `selectTab()` alongside `focusgroup="tablist nomemory"` so `Tab` skips inactive tabs in Safari/Firefox.
- Update `.dock-toggle` in `styles.css` to `min-block-size: 44px; padding-inline: 0.4rem;` and resize the checkbox to `24px × 24px` (`WCAG 2.5.8`).
- Move the inline `style="margin-block-start: 0.65rem"` in `web/index.html` into `.upload-field` in `styles.css`.

### 2B. Form Controls & Plain-English UX Writing (`web/index.html`)
- Replace `<select id="bot-provider">` (2 choices) with a clean `<fieldset class="segmented-radios"><legend>Meeting Bot Mode</legend>...</fieldset>` radio group for zero-click scanning.
- Replace internal developer jargon across labels and hints:
  - `API Passcode (CONTROL_API_TOKEN)` → `Workspace Access Key`
  - `Stable User ID (for Mem0 Memory)` → `Caller Memory Profile (optional)`
  - `Attendee (Self-Hosted MIT)` → `Self-Hosted Meeting Bot`
  - `Auto-fetched via /api/token if empty` → `Optional custom session token`

### 2C. Mobile (`390×844`) Priority & Stepper Readability (`web/src/styles.css`, `web/src/main.js`)
- Compact the disconnected video stage on viewports `<= 880px` (`[data-call-state="idle"] .video-frame { max-block-size: 240px; }`) and hide `.call-dock` until connected (`data-call-state="connected"`) so `Quick Join Call` sits cleanly in the mobile thumb zone on load, expanding back to full square when live.
- Update `.phase-stepper` at `<= 520px` so phase pills stay single-line (`flex` horizontal scroll or `Phase 1 · Consent`, `Phase 2 · Speech`, `Phase 3 · Pose`) without awkward 3-line wrapping.

**Exit Criteria:** Clean single-stop keyboard navigation in all browsers; mobile `Quick Join Call` reachable without scrolling past a giant empty player; 0 tap targets `< 24px`.

---

## Phase 3 — In-Call Telemetry, Twin Management & Perceived Performance (Next: Month 1)

**Goal:** Give callers full situational awareness, asset control, and responsive feedback during long jobs.

### 3A. Portrait Previews & Safe Twin Management (`services/control_api/app.py`, `web/src/main.js`)
- Add authenticated endpoints to `services/control_api/app.py`:
  - `GET /api/twins/{twin_id}/portrait` (`FileResponse` after `sanitize_twin_id`) so selecting a twin immediately previews their neutral `twin_portrait.png` inside `.video-frame` while idle instead of a black box.
  - `DELETE /api/twins/{twin_id}` (refusing `default` with `400`, deleting only the validated twin folder) with an explicit `<dialog>` confirmation in the UI so users can re-record a twin without inventing new names.

### 3B. Live Mic Meter, Room Copy & Bot Quick-Join (`web/src/main.js`, `web/index.html`)
- Add a slim live **Your Mic** input level bar inside `#call-dock` (driven by WebAudio `AnalyserNode` on the published mic track when unmuted) so callers immediately verify mic pickup.
- Expose active room name + one-click **`Copy Room`** button in `#call-dock` for multi-caller testing.
- Inside `#meet-status`, render an inline **`Join This Bot Room`** button right after `POST /api/meetings/join` succeeds so hosts can observe/hear their bot in one click.

### 3C. Onboarding Progress Stages (`web/src/twin_studio.js`)
- Replace the static `"Building Digital Twin..."` status with staged progress steps + an accessible `<progress>` bar (`Step 1/3: Uploading clip…` → `Step 2/3: Running voice & video pipeline…`) and client-side file size/duration feedback.

**Exit Criteria:** Hosts can preview twins visually, delete test twins cleanly, confirm mic pickup live, copy room IDs in 1 click, and monitor bot rooms seamlessly.

---

## Phase 4 — Live Captions, Offline Resilience & Automated UI Tests (Later)

1. **Live Closed Captions (`WCAG 1.2.4`):** Listen to LiveKit `RoomEvent.TranscriptionReceived` & `RoomEvent.ActiveSpeakersChanged` in `web/src/main.js` to display a toggleable live caption strip (`aria-live="polite"`) and active speaker ring on `.video-frame`.
2. **Local MediaPipe Asset Hosting:** Vendor `@mediapipe/tasks-vision` WASM + `face_landmarker.task` into `web/public/mediapipe/` instead of external `cdn.jsdelivr.net` / `storage.googleapis.com` URLs for reliable corporate/firewall behavior.
3. **Automated UI Regression Suite:** Add headless browser checks (`tests/` Playwright/Node or Vitest DOM suite) verifying dark/light contrast, roving tablist focus, `empty-stage` hiding, modal state reset, and mobile (`390×844`) zero horizontal overflow on every PR.

---

## Phase 5 — Final GPU Stack Verification (When RunPod Resumes)

1. Spin up GPU pod only after Phases 1–3 look clean locally in Chrome (`http://localhost:5173`).
2. Sync updated `web/`, `agent/`, `services/`, and `.env` (`AVATAR_WIDTH=512`, `AVATAR_HEIGHT=512`, `FLASHHEAD_SMART_COMPOSITE=false`, `AVATAR_MAX_BITRATE=3500000`, `CHATTERBOX_REP_PENALTY=1.4`).
3. Run live E2E voice + lip-sync + Twin Studio capture test (`Kapil` & new test twin) to verify smooth audio (`0` clock underruns), closed-mouth idle blinks, and crisp un-cropped `1:1` video.
