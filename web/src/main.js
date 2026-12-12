import { Room, RoomEvent, Track } from 'livekit-client';
import { LocalBlendshapeSensor } from './perception.js';
import { initTwinStudio, startLevelMeter } from './twin_studio.js';

const header = document.getElementById('app-header');
const headerTwinChip = document.getElementById('header-twin-chip');
const statusEl = document.getElementById('connection-status');
const form = document.getElementById('join-form');
const controlTokenInput = document.getElementById('control-token');
const toggleTokenBtn = document.getElementById('toggle-token-btn');
const callerInput = document.getElementById('caller-name');
const userIdInput = document.getElementById('caller-user-id');
const roomInput = document.getElementById('room-name');
const urlInput = document.getElementById('livekit-url');
const tokenInput = document.getElementById('room-token');
const connectBtn = document.getElementById('connect-btn');
const micBtn = document.getElementById('mic-btn');
const leaveBtn = document.getElementById('leave-btn');
const emotionToggle = document.getElementById('emotion-toggle');
const meetForm = document.getElementById('meet-form');
const meetUrlInput = document.getElementById('meeting-url');
const meetBtn = document.getElementById('meet-btn');
const meetStatusEl = document.getElementById('meet-status');
const twinSelect = document.getElementById('twin-select');
const twinAccessStatus = document.getElementById('twin-access-status');
const aiBadgeEl = document.querySelector('.ai-badge');
const videoEl = document.getElementById('twin-video');
const audioEl = document.getElementById('twin-audio');
const emptyStage = document.getElementById('empty-stage');
const emptyStageTitle = document.getElementById('empty-stage-title');
const emptyStageSubtitle = document.getElementById('empty-stage-subtitle');
const portraitImg = document.getElementById('twin-portrait');
const deleteTwinBtn = document.getElementById('delete-twin-btn');
const deleteDialog = document.getElementById('delete-twin-dialog');
const deleteTwinNameEl = document.getElementById('delete-twin-name');
const copyRoomBtn = document.getElementById('copy-room-btn');
const callMicLevel = document.getElementById('call-mic-level');
const joinBotRoomBtn = document.getElementById('join-bot-room-btn');
const stageFrame = document.getElementById('twin-stage');
const captionsEl = document.getElementById('captions');
const captionsLiveEl = document.getElementById('captions-live');
const captionsToggle = document.getElementById('captions-toggle');

const TOKEN_STORAGE_KEY = 'liveai_control_token';
const params = new URLSearchParams(window.location.search);
const demoMode = params.get('demo') === '1';
let activeRoom = null;
let demoFeed = null;
let micMuted = false;
let knownTwinIds = new Set();
let currentRoom = '';
let stopCallMeter = null;
let twinVideoIdentity = '';
const captionLines = new Map(); // segment id -> { who, text }; only the latest two are shown

const sensor = new LocalBlendshapeSensor((summary) => {
  if (!activeRoom || activeRoom.state !== 'connected') return;
  const payload = new TextEncoder().encode(JSON.stringify({ summary }));
  activeRoom.localParticipant
    .publishData(payload, { reliable: false, topic: 'emotion_state' })
    .catch(() => {});
});

function setStatus(text, { live = false } = {}) {
  statusEl.textContent = text;
  statusEl.classList.toggle('is-live', live);
}

function setEmptyStageMessage(title, subtitle) {
  if (emptyStageTitle) emptyStageTitle.textContent = title;
  if (emptyStageSubtitle) emptyStageSubtitle.textContent = subtitle;
}

function showEmptyStage(title, subtitle) {
  setEmptyStageMessage(title, subtitle);
  if (emptyStage) emptyStage.hidden = false;
}

function hideEmptyStage() {
  if (emptyStage) emptyStage.hidden = true;
}

const IDLE_TITLE = 'Ready to Connect';
const IDLE_SUBTITLE =
  'Choose a Digital Twin and click Quick Join Call, or dispatch your Twin into Google Meet or Zoom.';

function twinName() {
  return twinSelect?.options[twinSelect.selectedIndex]?.textContent || 'Twin';
}

// The twin is the agent (transcripts) or whoever publishes the stage video (the avatar worker's audio).
function isTwinParticipant(participant) {
  return Boolean(participant && (participant.isAgent || participant.identity === twinVideoIdentity));
}

function renderCaptions() {
  if (!captionsEl) return;
  captionsEl.replaceChildren(
    ...[...captionLines.values()].map(({ who, text }) => {
      const line = document.createElement('p');
      const speaker = document.createElement('strong');
      speaker.textContent = `${who}: `;
      line.append(speaker, text);
      return line;
    }),
  );
  captionsEl.hidden = !captionsToggle?.checked || captionLines.size === 0;
}

function showCaption(id, who, text, final) {
  captionLines.set(id, { who, text });
  while (captionLines.size > 2) captionLines.delete(captionLines.keys().next().value);
  renderCaptions();
  if (final && text.trim() && captionsToggle?.checked && captionsLiveEl) {
    captionsLiveEl.textContent = `${who}: ${text}`;
  }
}

function setTwinSpeaking(speaking) {
  stageFrame?.classList.toggle('is-speaking', speaking);
}

function clearCaptions() {
  captionLines.clear();
  renderCaptions();
  if (captionsLiveEl) captionsLiveEl.textContent = '';
  setTwinSpeaking(false);
}

function startCallMeter(stream) {
  stopCallMeter?.();
  stopCallMeter = startLevelMeter(stream, (level) => {
    if (callMicLevel) callMicLevel.value = level;
  });
}

function updateDeleteBtn() {
  if (!deleteTwinBtn) return;
  deleteTwinBtn.disabled =
    document.body.dataset.callState === 'connected' || !twinSelect || twinSelect.value === 'default';
}

function setCallState(connected, roomName = '') {
  document.body.dataset.callState = connected ? 'connected' : 'idle';
  currentRoom = connected ? roomName : '';
  updateDeleteBtn();
  if (joinBotRoomBtn) joinBotRoomBtn.disabled = connected;
  if (!connected) {
    stopCallMeter?.();
    stopCallMeter = null;
    twinVideoIdentity = '';
    clearCaptions();
  }
  micBtn.disabled = !connected;
  leaveBtn.disabled = !connected;
  connectBtn.disabled = connected;
  connectBtn.textContent = connected ? 'Connected to Call' : 'Quick Join Call';
  if (connected) {
    setStatus(`Live · ${roomName}`, { live: true });
    micMuted = false;
    micBtn.textContent = 'Mute Mic';
    micBtn.setAttribute('aria-pressed', 'false');
  } else {
    setStatus('Disconnected');
    showEmptyStage(IDLE_TITLE, IDLE_SUBTITLE);
  }
}

// ?demo=1 loopback: a canvas test feed stands in for the twin so call-stage UI can be styled with no LiveKit/GPU.
function startDemoFeed() {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 512;
  const ctx = canvas.getContext('2d');
  const t0 = performance.now();
  let raf = 0;
  const draw = () => {
    const t = (performance.now() - t0) / 1000;
    ctx.fillStyle = `hsl(${(t * 20) % 360} 40% 22%)`;
    ctx.fillRect(0, 0, 512, 512);
    ctx.fillStyle = '#e8c29f';
    ctx.beginPath();
    ctx.arc(256, 236, 120, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#4a1d1d';
    ctx.beginPath();
    ctx.ellipse(256, 300, 36, 4 + 14 * Math.abs(Math.sin(t * 6)), 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#ffffff';
    ctx.font = '600 22px system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(`DEMO FEED · ${t.toFixed(1)}s`, 256, 452);
    raf = requestAnimationFrame(draw);
  };
  draw();
  const stream = canvas.captureStream(30);
  videoEl.srcObject = stream;
  return {
    mic: null,
    captionTimer: 0,
    finalTimer: 0,
    stop() {
      cancelAnimationFrame(raf);
      clearInterval(this.captionTimer);
      clearTimeout(this.finalTimer);
      for (const track of [...stream.getTracks(), ...(this.mic?.getTracks() ?? [])]) track.stop();
      videoEl.srcObject = null;
    },
  };
}

async function connectDemoCall() {
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  setStatus('Connecting...');
  showEmptyStage('Connecting to Room...', 'Demo mode: simulating the LiveKit join.');
  await wait(800);
  showEmptyStage('Connected — Starting Twin Camera...', 'Joined room demo-room. Your AI Twin will appear in a moment.');
  await wait(1200);
  demoFeed = startDemoFeed();
  startDemoCaptions(demoFeed);
  // Real mic (if allowed) so the in-call level meter can be checked in demo mode too.
  demoFeed.mic = (await navigator.mediaDevices?.getUserMedia({ audio: true }).catch(() => null)) ?? null;
  if (demoFeed.mic) startCallMeter(demoFeed.mic);
  hideEmptyStage();
  setCallState(true, 'demo-room');
}

const DEMO_SCRIPT = [
  ['twin', 'Hi! I am your digital twin. How can I help you today?'],
  ['you', 'Can you hear me clearly?'],
  ['twin', 'Loud and clear. In demo mode these captions and the speaking ring are simulated.'],
];

// Demo mode: replay a scripted exchange (interim then final) so captions and the ring can be styled.
function startDemoCaptions(feed) {
  let step = 0;
  const say = () => {
    const [role, text] = DEMO_SCRIPT[step % DEMO_SCRIPT.length];
    const id = `demo-${step}`;
    const who = role === 'twin' ? twinName() : 'You';
    step += 1;
    setTwinSpeaking(role === 'twin');
    showCaption(id, who, `${text.split(' ').slice(0, 4).join(' ')}…`, false);
    feed.finalTimer = setTimeout(() => {
      showCaption(id, who, text, true);
      setTwinSpeaking(false);
    }, 900);
  };
  say();
  feed.captionTimer = setInterval(say, 3000);
}

function attachRemoteTrack(track, _publication, participant) {
  if (track.kind === Track.Kind.Video) {
    if (participant) twinVideoIdentity = participant.identity;
    track.attach(videoEl);
    hideEmptyStage();
  } else if (track.kind === Track.Kind.Audio) {
    track.attach(audioEl);
    audioEl.muted = false;
    audioEl.volume = 1.0;
    audioEl.play().catch(() => {
      setStatus('Audio blocked — click anywhere to unmute.', { live: true });
    });
  }
}

function detachRemoteTrack(track) {
  track.detach();
  if (track.kind === Track.Kind.Video && activeRoom?.state === 'connected') {
    showEmptyStage('Waiting for Twin Video', 'Reconnecting twin camera feed...');
  }
}

async function connectToCall(url, token) {
  if (activeRoom) {
    await activeRoom.disconnect();
  }
  const room = new Room({ adaptiveStream: false, dynacast: true });
  activeRoom = room;

  room.on(RoomEvent.TrackSubscribed, attachRemoteTrack);
  room.on(RoomEvent.TrackUnsubscribed, detachRemoteTrack);
  // livekit-client rebuilds these from the agent's lk.transcription text streams.
  room.on(RoomEvent.TranscriptionReceived, (segments, participant) => {
    const who = participant?.isLocal
      ? 'You'
      : isTwinParticipant(participant)
        ? twinName()
        : participant?.name || participant?.identity || 'Guest';
    for (const segment of segments) showCaption(segment.id, who, segment.text, segment.final);
  });
  room.on(RoomEvent.ActiveSpeakersChanged, (speakers) => {
    setTwinSpeaking(speakers.some(isTwinParticipant));
  });
  room.on(RoomEvent.AudioPlaybackStatusChanged, () => {
    if (!room.canPlaybackAudio) {
      setStatus('Audio paused — click the stage to enable sound.', { live: true });
      const resumeAudio = () => {
        room.startAudio().catch(() => {});
        document.removeEventListener('pointerdown', resumeAudio);
      };
      document.addEventListener('pointerdown', resumeAudio);
    }
  });
  room.on(RoomEvent.Disconnected, () => {
    sensor.stop();
    setCallState(false);
  });

  setStatus('Connecting...');
  showEmptyStage('Connecting to Room...', 'Joining LiveKit session and starting your Digital Twin...');
  await room.connect(url, token);
  await room.startAudio().catch(() => {});
  await room.localParticipant.setMicrophoneEnabled(true);
  const micTrack = room.localParticipant.getTrackPublication(Track.Source.Microphone)?.track?.mediaStreamTrack;
  if (micTrack) startCallMeter(new MediaStream([micTrack]));
  if (emotionToggle?.checked) {
    sensor.start().catch((err) => {
      console.warn('Blendshape perception unavailable:', err);
    });
  }

  // Attach any video/audio tracks that were already published right as we joined.
  let hasRemoteVideo = false;
  for (const participant of room.remoteParticipants.values()) {
    for (const pub of participant.trackPublications.values()) {
      if (pub.isSubscribed && pub.track) {
        attachRemoteTrack(pub.track, pub, participant);
        if (pub.track.kind === Track.Kind.Video) hasRemoteVideo = true;
      }
    }
  }
  if (!hasRemoteVideo) {
    showEmptyStage(
      'Connected — Starting Twin Camera...',
      `Joined room ${room.name}. Your AI Twin will appear in a moment.`,
    );
  }

  setCallState(true, room.name);
}

function getSavedToken() {
  return controlTokenInput?.value.trim() || sessionStorage.getItem(TOKEN_STORAGE_KEY) || '';
}

function saveToken(value) {
  const clean = (value || '').trim();
  if (clean) {
    sessionStorage.setItem(TOKEN_STORAGE_KEY, clean);
  } else {
    sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  }
  if (controlTokenInput && controlTokenInput.value.trim() !== clean) {
    controlTokenInput.value = clean;
  }
}

if (controlTokenInput) {
  const saved = sessionStorage.getItem(TOKEN_STORAGE_KEY) || '';
  if (saved) controlTokenInput.value = saved;
  controlTokenInput.addEventListener('input', () => {
    saveToken(controlTokenInput.value);
  });
}

toggleTokenBtn?.addEventListener('click', () => {
  if (!controlTokenInput) return;
  const reveal = controlTokenInput.type === 'password';
  controlTokenInput.type = reveal ? 'text' : 'password';
  toggleTokenBtn.setAttribute('aria-pressed', String(reveal));
  toggleTokenBtn.textContent = reveal ? 'Hide' : 'Show';
  toggleTokenBtn.setAttribute('aria-label', reveal ? 'Hide access key' : 'Show access key');
});

function getControlHeaders(extra = {}) {
  const token = getSavedToken();
  if (!token) return { ...extra };
  return { ...extra, 'X-Control-Token': token };
}

async function resolveConnectionCredentials() {
  const manualToken = tokenInput?.value.trim() || '';
  const manualUrl = urlInput?.value.trim() || '';
  if (manualToken && manualUrl) {
    return { url: manualUrl, token: manualToken };
  }

  const room = roomInput?.value.trim() || undefined;
  const name = callerInput?.value.trim() || 'Caller';
  const twinId = twinSelect?.value || 'default';
  const userId = userIdInput?.value.trim() || undefined;

  const resp = await fetch('/api/token', {
    method: 'POST',
    headers: getControlHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ room, name, twin_id: twinId, user_id: userId }),
  });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({}));
    throw new Error(err.detail || `Token API error (${resp.status})`);
  }
  return resp.json();
}

function initTabs() {
  const tablist = document.querySelector('[role="tablist"]');
  if (!tablist) return;
  const tabs = [...tablist.querySelectorAll('[role="tab"]')];
  const panels = [
    document.getElementById('panel-call'),
    document.getElementById('panel-meet'),
  ];

  function selectTab(index, { moveFocus = false } = {}) {
    tabs.forEach((tab, idx) => {
      const active = idx === index;
      tab.setAttribute('aria-selected', String(active));
      tab.tabIndex = active ? 0 : -1;
      tab.toggleAttribute('focusgroupstart', active);
      const panel = panels[idx];
      if (!panel) return;
      if (active) {
        panel.removeAttribute('hidden');
        panel.setAttribute('tabindex', '0');
      } else {
        panel.setAttribute('hidden', 'until-found');
        panel.removeAttribute('tabindex');
      }
      if (active && moveFocus) tab.focus();
    });
  }

  tabs.forEach((tab, idx) => {
    tab.addEventListener('click', () => selectTab(idx));
    tab.addEventListener('keydown', (e) => {
      let nextIdx = -1;
      if (e.key === 'ArrowRight') nextIdx = (idx + 1) % tabs.length;
      else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + tabs.length) % tabs.length;
      else if (e.key === 'Home') nextIdx = 0;
      else if (e.key === 'End') nextIdx = tabs.length - 1;
      if (nextIdx >= 0) {
        e.preventDefault();
        selectTab(nextIdx, { moveFocus: true });
      }
    });
  });

  panels.forEach((panel, idx) => {
    panel?.addEventListener('beforematch', () => selectTab(idx));
  });
  selectTab(0);
}

form?.addEventListener('submit', async (e) => {
  e.preventDefault();
  connectBtn.disabled = true;
  connectBtn.textContent = 'Joining...';
  try {
    if (demoMode) {
      await connectDemoCall();
      return;
    }
    const creds = await resolveConnectionCredentials();
    await connectToCall(creds.url, creds.token);
  } catch (err) {
    setCallState(false);
    setStatus(`Connection failed: ${err.message || err}`);
    showEmptyStage('Connection Failed', `${err.message || err}`);
  }
});

micBtn?.addEventListener('click', async () => {
  if (!activeRoom && !demoFeed) return;
  micMuted = !micMuted;
  await activeRoom?.localParticipant.setMicrophoneEnabled(!micMuted);
  for (const track of demoFeed?.mic?.getAudioTracks() ?? []) track.enabled = !micMuted;
  micBtn.textContent = micMuted ? 'Unmute Mic' : 'Mute Mic';
  micBtn.setAttribute('aria-pressed', String(micMuted));
});

leaveBtn?.addEventListener('click', async () => {
  sensor.stop();
  if (demoFeed) {
    demoFeed.stop();
    demoFeed = null;
    setCallState(false);
  }
  if (activeRoom) {
    await activeRoom.disconnect();
    activeRoom = null;
  }
});

copyRoomBtn?.addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(currentRoom);
    copyRoomBtn.textContent = 'Copied!';
  } catch {
    copyRoomBtn.textContent = 'Copy failed';
  }
  setTimeout(() => {
    copyRoomBtn.textContent = 'Copy Room';
  }, 1500);
});

joinBotRoomBtn?.addEventListener('click', () => {
  if (roomInput) roomInput.value = joinBotRoomBtn.dataset.room || '';
  joinBotRoomBtn.hidden = true;
  form?.requestSubmit();
});

captionsToggle?.addEventListener('change', renderCaptions);

emotionToggle?.addEventListener('change', () => {
  if (!activeRoom || activeRoom.state !== 'connected') return;
  if (emotionToggle.checked) {
    sensor.start().catch((err) => console.warn('Blendshape sensor error:', err));
  } else {
    sensor.stop();
  }
});

meetForm?.addEventListener('submit', async (e) => {
  e.preventDefault();
  const meetingUrl = meetUrlInput?.value.trim();
  const room = roomInput?.value.trim() || undefined;
  const provider = meetForm.elements.botProvider?.value || 'attendee';
  const twinId = twinSelect?.value || 'default';
  if (!meetingUrl) return;

  meetBtn.disabled = true;
  if (joinBotRoomBtn) joinBotRoomBtn.hidden = true;
  meetStatusEl.classList.remove('is-error');
  meetStatusEl.textContent = 'Dispatching Twin bot to meeting...';
  try {
    const resp = await fetch('/api/meetings/join', {
      method: 'POST',
      headers: getControlHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({ meeting_url: meetingUrl, room, provider, twin_id: twinId }),
    });
    const rawText = await resp.text();
    let data = {};
    try {
      data = rawText ? JSON.parse(rawText) : {};
    } catch {
      data = { detail: rawText };
    }
    if (!resp.ok) {
      throw new Error(data.detail || `HTTP ${resp.status}`);
    }
    meetStatusEl.textContent = `Bot dispatched to room ${data.room} via ${data.provider}.`;
    if (joinBotRoomBtn) {
      joinBotRoomBtn.dataset.room = data.room;
      joinBotRoomBtn.hidden = false;
    }
  } catch (err) {
    meetStatusEl.classList.add('is-error');
    meetStatusEl.textContent = `Bot dispatch failed: ${err.message || err}`;
  } finally {
    meetBtn.disabled = false;
  }
});

// Auto-connect in chromeless bot camera mode (?bot=1&url=...&token=...)
if (params.get('bot') === '1') {
  document.body.classList.add('bot-mode');
  if (header) header.setAttribute('aria-hidden', 'true');
  const botUrl = params.get('url');
  const botToken = params.get('token');
  if (botUrl && botToken) {
    connectToCall(botUrl, botToken).catch((err) => {
      console.error('Bot auto-connect failed:', err);
    });
  }
} else {
  initTabs();

  function setTwinAccessMessage(text, isError = false) {
    if (!twinAccessStatus) return;
    twinAccessStatus.textContent = text;
    twinAccessStatus.classList.toggle('is-error', isError);
    twinAccessStatus.hidden = !text;
  }

  async function refreshTwins() {
    if (!twinSelect) return;
    const prevValue = twinSelect.value;
    try {
      const resp = await fetch('/api/twins', { headers: getControlHeaders() });
      if (resp.status === 401) {
        knownTwinIds = new Set();
        if (getSavedToken()) {
          setTwinAccessMessage('That access key was not accepted. Check it and try again.', true);
        } else {
          setTwinAccessMessage('Enter your access key below to load your twins.');
        }
        return;
      }
      if (resp.status === 503) {
        setTwinAccessMessage('The server has no access key configured yet (set CONTROL_API_TOKEN).', true);
        return;
      }
      if (!resp.ok) return;
      const data = await resp.json();
      if (!Array.isArray(data.twins)) return;
      setTwinAccessMessage('');
      knownTwinIds = new Set(data.twins.map((twin) => twin.id));
      if (data.twins.length === 0) return;
      twinSelect.innerHTML = '';
      for (const twin of data.twins) {
        const opt = document.createElement('option');
        opt.value = twin.id;
        opt.textContent = twin.subject_name;
        twinSelect.appendChild(opt);
      }
      if ([...twinSelect.options].some((o) => o.value === prevValue)) {
        twinSelect.value = prevValue;
      }
    } catch {
      // Control API optional in standalone static mode
    }
  }

  let portraitUrl = '';
  let portraitSeq = 0;

  // <img> cannot send the access key header, so fetch the portrait and show it as a blob URL.
  async function loadPortrait() {
    if (!portraitImg || !twinSelect) return;
    const seq = (portraitSeq += 1);
    const twinId = twinSelect.value;
    const label = twinSelect.options[twinSelect.selectedIndex]?.textContent || 'the selected twin';
    try {
      const resp = await fetch(`/api/twins/${encodeURIComponent(twinId)}/portrait`, {
        headers: getControlHeaders(),
      });
      const blob = resp.ok ? await resp.blob() : null;
      if (seq !== portraitSeq) return;
      if (portraitUrl) URL.revokeObjectURL(portraitUrl);
      portraitUrl = blob ? URL.createObjectURL(blob) : '';
    } catch {
      if (seq !== portraitSeq) return;
      if (portraitUrl) URL.revokeObjectURL(portraitUrl);
      portraitUrl = '';
    }
    if (portraitUrl) {
      portraitImg.src = portraitUrl;
      portraitImg.alt = `Portrait of ${label}`;
    } else {
      portraitImg.removeAttribute('src');
    }
    portraitImg.hidden = !portraitUrl;
  }

  function updateBadgeFromSelect() {
    if (!twinSelect) return;
    const selectedLabel = twinSelect.options[twinSelect.selectedIndex]?.textContent || 'Alex';
    if (aiBadgeEl) aiBadgeEl.textContent = `AI Digital Twin · ${selectedLabel}`;
    if (headerTwinChip) headerTwinChip.textContent = selectedLabel;
    updateDeleteBtn();
    loadPortrait();
  }

  deleteTwinBtn?.addEventListener('click', () => {
    if (!deleteDialog || !twinSelect) return;
    if (deleteTwinNameEl) {
      deleteTwinNameEl.textContent = twinSelect.options[twinSelect.selectedIndex]?.textContent || 'twin';
    }
    deleteDialog.returnValue = '';
    deleteDialog.showModal();
  });

  deleteDialog?.addEventListener('close', async () => {
    if (deleteDialog.returnValue !== 'delete' || !twinSelect) return;
    const twinId = twinSelect.value;
    const label = twinSelect.options[twinSelect.selectedIndex]?.textContent || twinId;
    if (deleteTwinBtn) deleteTwinBtn.disabled = true;
    try {
      const resp = await fetch(`/api/twins/${encodeURIComponent(twinId)}`, {
        method: 'DELETE',
        headers: getControlHeaders(),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${resp.status}`);
      }
      twinSelect.value = 'default';
      await refreshTwins();
      updateBadgeFromSelect();
      setTwinAccessMessage(`Deleted "${label}".`);
    } catch (err) {
      setTwinAccessMessage(`Could not delete twin: ${err.message || err}`, true);
      updateDeleteBtn();
    }
  });

  twinSelect?.addEventListener('change', updateBadgeFromSelect);
  controlTokenInput?.addEventListener('change', () => refreshTwins().then(updateBadgeFromSelect));

  refreshTwins().then(updateBadgeFromSelect);
  initTwinStudio({
    getHeaders: getControlHeaders,
    getToken: getSavedToken,
    getKnownTwinIds: () => knownTwinIds,
    setToken: (tok) => {
      saveToken(tok);
      refreshTwins().then(updateBadgeFromSelect);
    },
    onTwinCreated: (twin) => {
      refreshTwins().then(() => {
        if (twinSelect && twin?.id) twinSelect.value = twin.id;
        updateBadgeFromSelect();
      });
    },
  });
}
