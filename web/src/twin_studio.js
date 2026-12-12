const TELEPROMPTER_PHASES = [
  {
    untilSec: 15,
    label: 'Phase 1 (0:00-0:15) — Spoken Consent',
    script:
      'Say clearly: "I, [Your Full Name], consent to the creation and real-time conversational use of a digital twin replica of my voice and likeness."',
  },
  {
    untilSec: 75,
    label: 'Phase 2 (0:15-1:15) — Expressive Speech',
    script:
      'Speak naturally for ~60 seconds with varied warm, curious, and focused tone while facing the camera.',
  },
  {
    untilSec: 120,
    label: 'Phase 3 (1:15-2:00) — Silent Attentive Listening',
    script:
      'Stop speaking and look calmly at the camera for 30-45 seconds: blink naturally, breathe, and give a few gentle nods.',
  },
];

function installDialogClosedByFallback(dialog) {
  if ('closedBy' in HTMLDialogElement.prototype) return;
  const outside = (e) => {
    const r = dialog.getBoundingClientRect();
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
  };
  let pressedOutside = false;
  dialog.addEventListener('pointerdown', (e) => {
    pressedOutside = outside(e);
  });
  dialog.addEventListener('pointerup', (e) => {
    if (pressedOutside && outside(e)) {
      dialog.close();
    }
  });
}

function getPromptForSecond(elapsedSec) {
  for (const phase of TELEPROMPTER_PHASES) {
    if (elapsedSec < phase.untilSec) return phase;
  }
  return TELEPROMPTER_PHASES[TELEPROMPTER_PHASES.length - 1];
}

export function initTwinStudio({ getHeaders, onTwinCreated }) {
  const openBtn = document.getElementById('open-twin-studio');
  const dialog = document.getElementById('twin-dialog');
  const closeBtn = document.getElementById('close-twin-dialog');
  const form = document.getElementById('twin-onboard-form');
  const subjectInput = document.getElementById('twin-subject-name');
  const fileInput = document.getElementById('twin-video-file');
  const previewVideo = document.getElementById('recorder-preview');
  const startRecBtn = document.getElementById('start-rec-btn');
  const stopRecBtn = document.getElementById('stop-rec-btn');
  const phaseLabelEl = document.getElementById('teleprompter-phase');
  const scriptEl = document.getElementById('teleprompter-script');
  const timerEl = document.getElementById('rec-timer');
  const micMeterEl = document.getElementById('rec-mic-level');
  const statusEl = document.getElementById('twin-upload-status');
  const submitBtn = document.getElementById('onboard-submit-btn');

  if (!openBtn || !dialog) return;

  installDialogClosedByFallback(dialog);

  let stream = null;
  let recorder = null;
  let chunks = [];
  let recordedBlob = null;
  let timerId = 0;
  let recStartMs = 0;
  let audioCtx = null;
  let meterRaf = 0;
  let peakMicLevel = 0;

  function releaseMedia() {
    if (meterRaf) {
      cancelAnimationFrame(meterRaf);
      meterRaf = 0;
    }
    if (audioCtx) {
      audioCtx.close().catch(() => {});
      audioCtx = null;
    }
    if (micMeterEl) micMeterEl.value = 0;
    if (stream) {
      for (const track of stream.getTracks()) track.stop();
      stream = null;
    }
    if (previewVideo) previewVideo.srcObject = null;
  }

  function stopCameraAndTimer({ immediateRelease = false } = {}) {
    if (timerId) {
      clearInterval(timerId);
      timerId = 0;
    }
    if (recorder && recorder.state !== 'inactive') {
      recorder.stop();
      if (immediateRelease) releaseMedia();
      return;
    }
    releaseMedia();
  }

  function startMicMeter(mediaStream) {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx || !micMeterEl) return;
    try {
      audioCtx = new AudioCtx();
      const source = audioCtx.createMediaStreamSource(mediaStream);
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 512;
      source.connect(analyser);
      const buf = new Uint8Array(analyser.fftSize);
      const tick = () => {
        if (!audioCtx || !micMeterEl) return;
        analyser.getByteTimeDomainData(buf);
        let sumSq = 0;
        for (let i = 0; i < buf.length; i += 1) {
          const norm = (buf[i] - 128) / 128;
          sumSq += norm * norm;
        }
        const rms = Math.min(1, Math.sqrt(sumSq / buf.length) * 3.0);
        peakMicLevel = Math.max(peakMicLevel, rms);
        micMeterEl.value = rms;
        meterRaf = requestAnimationFrame(tick);
      };
      meterRaf = requestAnimationFrame(tick);
    } catch {
      // Audio meter optional if AudioContext is blocked
    }
  }

  openBtn.addEventListener('click', () => {
    dialog.showModal();
  });

  closeBtn?.addEventListener('click', () => {
    dialog.close('cancel');
  });

  dialog.addEventListener('close', () => {
    stopCameraAndTimer({ immediateRelease: true });
    dialog.returnValue = '';
  });

  startRecBtn?.addEventListener('click', async () => {
    try {
      releaseMedia();
      recordedBlob = null;
      if (fileInput) fileInput.value = '';
      chunks = [];
      peakMicLevel = 0;

      stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      previewVideo.srcObject = stream;
      startMicMeter(stream);

      const recOptions = MediaRecorder.isTypeSupported('video/webm;codecs=vp8,opus')
        ? { mimeType: 'video/webm;codecs=vp8,opus', videoBitsPerSecond: 6_000_000 }
        : { videoBitsPerSecond: 6_000_000 };
      recorder = recOptions ? new MediaRecorder(stream, recOptions) : new MediaRecorder(stream);

      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunks.push(e.data);
      };
      recorder.onstop = () => {
        recordedBlob = new Blob(chunks, { type: recorder.mimeType || 'video/webm' });
        releaseMedia();
        startRecBtn.disabled = false;
        stopRecBtn.disabled = true;
        if (peakMicLevel < 0.015) {
          statusEl.textContent =
            'Warning: Mic level stayed near zero during recording. Check Chrome mic input/mute before building.';
        } else {
          statusEl.textContent = `Recorded ${(recordedBlob.size / (1024 * 1024)).toFixed(2)} MB clip ready to build.`;
        }
      };

      recorder.start(500);
      recStartMs = performance.now();
      startRecBtn.disabled = true;
      stopRecBtn.disabled = false;
      statusEl.textContent = 'Recording... read through the 3 teleprompter phases.';

      timerId = setInterval(() => {
        const elapsed = (performance.now() - recStartMs) / 1000;
        const mins = String(Math.floor(elapsed / 60)).padStart(2, '0');
        const secs = String(Math.floor(elapsed % 60)).padStart(2, '0');
        timerEl.textContent = `${mins}:${secs}`;
        const phase = getPromptForSecond(elapsed);
        phaseLabelEl.textContent = phase.label;
        scriptEl.textContent = phase.script;
      }, 250);
    } catch (err) {
      releaseMedia();
      statusEl.textContent = `Camera/mic error: ${err.message || err}`;
    }
  });

  stopRecBtn?.addEventListener('click', () => {
    stopCameraAndTimer({ immediateRelease: false });
  });

  form?.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (recorder && recorder.state === 'recording') {
      statusEl.textContent = 'Click Stop Recording first before building the twin.';
      return;
    }
    const subjectName = subjectInput?.value.trim();
    const file = fileInput?.files?.[0] || recordedBlob;
    if (!subjectName || !file) {
      statusEl.textContent = 'Provide a twin name and record or select a consent video first.';
      return;
    }

    submitBtn.disabled = true;
    statusEl.textContent = 'Processing consent video into Twin assets via FFmpeg...';

    try {
      const fd = new FormData();
      fd.append('subject_name', subjectName);
      fd.append('video', file, file.name || 'consent_recording.webm');
      const headers = getHeaders ? getHeaders() : {};
      const resp = await fetch('/api/twins/onboard', { method: 'POST', headers, body: fd });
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
      statusEl.textContent = `Twin "${data.twin.subject_name}" created (${data.twin.total_duration_sec}s).`;
      onTwinCreated?.(data.twin);
    } catch (err) {
      statusEl.textContent = `Onboarding failed: ${err.message || err}`;
    } finally {
      submitBtn.disabled = false;
    }
  });
}
