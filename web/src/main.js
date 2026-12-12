import { Room, RoomEvent, Track } from 'livekit-client';
import { LocalBlendshapeSensor } from './perception.js';
import { initTwinStudio } from './twin_studio.js';

const header = document.getElementById('app-header');
const statusEl = document.getElementById('connection-status');
const form = document.getElementById('join-form');
const controlTokenInput = document.getElementById('control-token');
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
const botProviderSelect = document.getElementById('bot-provider');
const meetBtn = document.getElementById('meet-btn');
const meetStatusEl = document.getElementById('meet-status');
const twinSelect = document.getElementById('twin-select');
const aiBadgeEl = document.querySelector('.ai-badge');
const videoEl = document.getElementById('twin-video');
const audioEl = document.getElementById('twin-audio');
const emptyStage = document.getElementById('empty-stage');

let activeRoom = null;
let micMuted = false;
const sensor = new LocalBlendshapeSensor((summary) => {
  if (!activeRoom || activeRoom.state !== 'connected') return;
  const payload = new TextEncoder().encode(JSON.stringify({ summary }));
  activeRoom.localParticipant
    .publishData(payload, { reliable: false, topic: 'emotion_state' })
    .catch(() => {});
});

function setStatus(text) {
  statusEl.textContent = text;
}

function attachRemoteTrack(track) {
  if (track.kind === Track.Kind.Video) {
    track.attach(videoEl);
    emptyStage.hidden = true;
  } else if (track.kind === Track.Kind.Audio) {
    track.attach(audioEl);
    audioEl.muted = false;
    audioEl.volume = 1.0;
    audioEl.play().catch(() => {
      setStatus('Audio blocked by browser — click anywhere on page to unmute.');
    });
  }
}

async function connectToCall(url, token) {
  if (activeRoom) {
    await activeRoom.disconnect();
  }
  const room = new Room({ adaptiveStream: true, dynacast: true });
  activeRoom = room;

  room.on(RoomEvent.TrackSubscribed, attachRemoteTrack);
  room.on(RoomEvent.AudioPlaybackStatusChanged, () => {
    if (!room.canPlaybackAudio) {
      setStatus('Audio playback paused — click the stage to enable sound.');
      const resumeAudio = () => {
        room.startAudio().catch(() => {});
        document.removeEventListener('pointerdown', resumeAudio);
      };
      document.addEventListener('pointerdown', resumeAudio);
    }
  });
  room.on(RoomEvent.Disconnected, () => {
    sensor.stop();
    setStatus('Disconnected');
    emptyStage.hidden = false;
    micBtn.disabled = true;
    leaveBtn.disabled = true;
    connectBtn.disabled = false;
  });

  setStatus('Connecting...');
  await room.connect(url, token);
  await room.startAudio().catch(() => {});
  await room.localParticipant.setMicrophoneEnabled(true);
  if (emotionToggle?.checked) {
    sensor.start().catch((err) => {
      console.warn('Blendshape perception unavailable:', err);
    });
  }

  setStatus(`Connected: ${room.name}`);
  micMuted = false;
  micBtn.textContent = 'Mute Mic';
  micBtn.setAttribute('aria-pressed', 'false');
  micBtn.disabled = false;
  leaveBtn.disabled = false;
  connectBtn.disabled = true;
}

const TOKEN_STORAGE_KEY = 'liveai_control_token';
if (controlTokenInput) {
  const saved = sessionStorage.getItem(TOKEN_STORAGE_KEY) || '';
  if (saved) controlTokenInput.value = saved;
  controlTokenInput.addEventListener('change', () => {
    sessionStorage.setItem(TOKEN_STORAGE_KEY, controlTokenInput.value.trim());
  });
}

function getControlHeaders(extra = {}) {
  const token =
    controlTokenInput?.value.trim() || sessionStorage.getItem(TOKEN_STORAGE_KEY) || '';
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

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  connectBtn.disabled = true;
  try {
    const creds = await resolveConnectionCredentials();
    await connectToCall(creds.url, creds.token);
  } catch (err) {
    setStatus(`Connection failed: ${err.message || err}`);
    connectBtn.disabled = false;
  }
});

micBtn.addEventListener('click', async () => {
  if (!activeRoom) return;
  micMuted = !micMuted;
  await activeRoom.localParticipant.setMicrophoneEnabled(!micMuted);
  micBtn.textContent = micMuted ? 'Unmute Mic' : 'Mute Mic';
  micBtn.setAttribute('aria-pressed', String(micMuted));
});

leaveBtn.addEventListener('click', async () => {
  sensor.stop();
  if (activeRoom) {
    await activeRoom.disconnect();
    activeRoom = null;
  }
});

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
  const provider = botProviderSelect?.value || 'attendee';
  const twinId = twinSelect?.value || 'default';
  if (!meetingUrl) return;

  meetBtn.disabled = true;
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
  } catch (err) {
    meetStatusEl.textContent = `Bot dispatch failed: ${err.message || err}`;
  } finally {
    meetBtn.disabled = false;
  }
});

// Auto-connect in chromeless bot camera mode (?bot=1&url=...&token=...)
const params = new URLSearchParams(window.location.search);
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
  async function refreshTwins() {
    if (!twinSelect) return;
    try {
      const resp = await fetch('/api/twins', { headers: getControlHeaders() });
      if (!resp.ok) return;
      const data = await resp.json();
      if (!Array.isArray(data.twins) || data.twins.length === 0) return;
      twinSelect.innerHTML = '';
      for (const twin of data.twins) {
        const opt = document.createElement('option');
        opt.value = twin.id;
        opt.textContent = twin.subject_name;
        twinSelect.appendChild(opt);
      }
    } catch {
      // Control API optional in standalone static mode
    }
  }
  function updateBadgeFromSelect() {
    if (!aiBadgeEl || !twinSelect) return;
    const selectedLabel = twinSelect.options[twinSelect.selectedIndex]?.textContent || 'Alex';
    aiBadgeEl.textContent = `AI Digital Twin · ${selectedLabel}`;
  }

  twinSelect?.addEventListener('change', updateBadgeFromSelect);
  controlTokenInput?.addEventListener('change', () => refreshTwins().then(updateBadgeFromSelect));

  refreshTwins().then(updateBadgeFromSelect);
  initTwinStudio({
    getHeaders: getControlHeaders,
    onTwinCreated: (twin) => {
      refreshTwins().then(() => {
        if (twinSelect && twin?.id) twinSelect.value = twin.id;
        updateBadgeFromSelect();
      });
    },
  });
}
