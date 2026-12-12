# Phase-Wise UI/UX & Accessibility Remediation Plan

This plan resolves every issue found in the UI/UX & WCAG 2.2 AA audit across **`web/`** and **`services/control_api/app.py`**. Phases **0–4 run 100% locally on your Mac ($0 GPU cost)** before syncing to a RunPod GPU pod in Phase 5.

The full repository document is also saved at [`reports/Live_AI_Human_UI_UX_Remediation_Plan.md`](reports/Live_AI_Human_UI_UX_Remediation_Plan.md).

---

## Phase 0 — Zero-GPU Local Preview & Visual Harness
- Keep local `control_api` (`:8004`) + Vite (`:5173`) running with `CONTROL_API_TOKEN=local-ui-dev`.
- Add a `?demo=1` loopback preview in [main.js](web/src/main.js) drawing a canvas test feed so active call-stage states (dock, badges, disconnect, speaker state, captions) can be styled and tested locally without LiveKit Cloud or GPU containers.
- Unblock Chrome DevTools (`System Settings > Privacy & Security > Files & Folders` for Terminal/IDE) or run local Playwright Chromium across desktop (`1280×800`), tablet (`768×1024`), and mobile (`390×844`) viewports in both light and dark modes.

---

## Phase 1 — Critical Contrast & Blocking Flow Fixes (High Impact, Low Effort)
1. **WCAG 1.4.3 & 1.4.11 Token Fixes ([styles.css](web/src/styles.css)):**
   - Fix Dark-Mode `.btn-primary` contrast (**2.72:1** → **≥ 4.5:1** AA via dark ink `#071327` on `#5b9dff` (**6.82:1**) or `#1d4ed8` fill with `#ffffff` (**6.70:1**)).
   - Fix Dark-Mode `.btn-danger` contrast (**3.76:1** → **6.47:1** via `#b91c1c`).
   - Separate subtle layout borders (`--border`) from interactive `--control-border` (`>= 3.2:1` in light & dark themes, fixing **1.38:1** / **1.36:1** form boundaries).
   - Add crisp `:hover`, `:active`, and readable `:disabled` button states.
2. **Recorded Clip Review Playback ([twin_studio.js](web/src/twin_studio.js)):**
   - Replace the black empty box after clicking `Stop Recording` with live video/audio playback (`URL.createObjectURL(recordedBlob)`, `controls = true`, properly revoked on re-record or close).
3. **Auth Visibility & Duplicate Pre-Validation ([main.js](web/src/main.js), [twin_studio.js](web/src/twin_studio.js)):**
   - Show an explicit unlock message when `/api/twins` returns `401`/`503` instead of failing silently.
   - Check duplicate twin names client-side on blur / record start against fetched twins instead of failing `409` after a 30s upload.

---

## Phase 2 — Keyboard Accessibility, Form Ergonomics & Mobile Priority
1. **Roving Tabindex & Target Sizing ([index.html](web/index.html), [main.js](web/src/main.js), [styles.css](web/src/styles.css)):**
   - Manage `tabIndex = 0` / `-1` in `selectTab()` for Safari/Firefox tablist navigation.
   - Bump `.dock-toggle` checkbox from `22×22px` to `24×24px` inside a `44px` hit row (`WCAG 2.5.8`).
   - Replace inline `style="margin-block-start: 0.65rem"` with a clean utility/CSS class.
2. **Forms & Plain-English Labels ([index.html](web/index.html)):**
   - Convert the 2-option Bot Provider `<select>` into visible `<fieldset>` radio pills (`Self-Hosted Meeting Bot` / `Managed Meeting Bot`).
   - Replace jargon (`CONTROL_API_TOKEN`, `Mem0`, `Attendee (Self-Hosted MIT)`) with caller-friendly labels (`Workspace Access Key`, `Caller Memory Profile`).
3. **Mobile Thumb Zone & Stepper Layout ([styles.css](web/src/styles.css), [main.js](web/src/main.js)):**
   - Add a `data-call-state` attribute (`idle` / `connected`; none exists yet), collapse `.call-dock` while `idle`, and cap idle mobile `.video-frame` height (`200px`) so `Quick Join Call` stays immediately visible without scrolling.
   - Make `.phase-stepper` clean on `390px` viewports without cramped multi-line pill wrapping.

---

## Phase 3 — Twin Management, Live Audio Telemetry & Onboarding Progress
1. **Twin Portrait Previews & Delete Endpoint ([services/control_api/app.py](services/control_api/app.py), [main.js](web/src/main.js)):**
   - Add `GET /api/twins/{twin_id}/portrait` and `DELETE /api/twins/{twin_id}` (`default` protected) so the stage previews the selected twin's photo before joining and users can cleanly delete/redo test twins.
2. **Live Mic Activity, Copy Room & Bot Room Quick-Join ([main.js](web/src/main.js)):**
   - Display a live mic level meter inside `#call-dock`, a `Copy Room` share button while live, and a one-click `Join This Bot Room` action after bot dispatch.
3. **Staged Upload Feedback ([twin_studio.js](web/src/twin_studio.js)):**
   - Show `<progress>` + step states (`Uploading clip…` → `Verifying consent & building twin…`).

---

## Phase 4 — Live Captions, Offline Assets & Automated UI Regression Tests
- Wire LiveKit `RoomEvent.TranscriptionReceived` & `ActiveSpeakersChanged` into a toggleable caption bar (`WCAG 1.2.4`, live captions).
- Serve `@mediapipe/tasks-vision` WASM from the installed npm package (Vite `?url` imports) and vendor the face model under `web/public/mediapipe/` instead of external CDNs.
- Add automated headless UI/contrast/overflow assertions (`pytest` + Vite + headless browser checks). There is no CI config and no Playwright dependency yet, so both must be added first.

---

## Phase 5 — Final GPU End-to-End Verification (RunPod)
- Deploy verified changes to your restarted GPU pod, keep `AVATAR_WIDTH=512`, `AVATAR_HEIGHT=512`, `FLASHHEAD_SMART_COMPOSITE=false`, `AVATAR_MAX_BITRATE=3500000`, `CHATTERBOX_REP_PENALTY=1.4`, and run final end-to-end voice, lip-sync, and Twin Studio validation.

---

## Open Decisions Before Starting Implementation
1. Should we implement **Phases 0–2 first** (immediate local contrast, clip review playback, auth prompt, mobile layout, radio toggle, roving tabindex) and pause for you to visually test at `http://localhost:5173`, or build **Phases 0–3** together (adding portrait preview, twin deletion, mic meter, Copy Room / bot-room quick-join, and staged upload progress)?
2. For production auth later: do you want callers to manually enter the Workspace Access Key (`#control-token`), or should we support a URL invite / server-side login session so callers never see a passcode field?
