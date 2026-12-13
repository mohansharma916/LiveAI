const PHASES = [
  {
    index: 0,
    title: 'Phase 1 of 3 — Spoken Consent',
    recordLabel: 'Record Phase 1 (Consent Only)',
    autoAdvanceAfterSec: 12,
    nextLabel: 'Next: Phase 2 — Speech (EN + Hindi) →',
    buildScript: (name) =>
      `Say clearly: "I, ${name || '[Your Name]'}, consent to the creation and real-time conversational use of a digital twin replica of my voice and likeness."`,
  },
  {
    index: 1,
    title: 'Phase 2 of 3 — Speech (EN + Hindi, ~20s)',
    recordLabel: 'Record Phase 2 (Speech Only)',
    autoAdvanceAfterSec: 36,
    nextLabel: 'Next: Phase 3 — Silent Pose →',
    buildScript: () =>
      [
        'Read both lines aloud naturally (~10s each) so your English and Hindi accents match:',
        'English: "Hello! Great to meet you today. Tell me what you are building and how I can help."',
        'Hindi: "नमस्ते! आपसे मिलकर बहुत अच्छा लगा। बताइए, आज हम किस विषय पर बात करें? मुझे आपकी मदद करके खुशी होगी।"',
      ].join('\n'),
  },
  {
    index: 2,
    title: 'Phase 3 of 3 — Silent Attentive Pose (5-8s)',
    recordLabel: 'Record Phase 3 (Pose Video)',
    autoAdvanceAfterSec: null,
    nextLabel: null,
    buildScript: () =>
      'Stop speaking completely and look calmly at the camera for 5-8 seconds with lips resting closed and natural blinks.',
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

// Mirrors sanitize_twin_id() in agent/twin_registry.py so duplicates are caught before upload.
export function twinIdFromName(name) {
  const cleaned = String(name || '')
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, '-')
    .replace(/^-+|-+$/g, '');
  return cleaned || 'default';
}

// Calls onLevel(0..1) every animation frame with the stream's RMS level; returns a stop() function.
export function startLevelMeter(mediaStream, onLevel) {
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) return () => {};
  let ctx = null;
  let raf = 0;
  try {
    ctx = new AudioCtx();
    ctx.resume().catch(() => {}); // Safari may create it suspended outside a click handler
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 512;
    ctx.createMediaStreamSource(mediaStream).connect(analyser);
    const buf = new Uint8Array(analyser.fftSize);
    const tick = () => {
      analyser.getByteTimeDomainData(buf);
      let sumSq = 0;
      for (let i = 0; i < buf.length; i += 1) {
        const norm = (buf[i] - 128) / 128;
        sumSq += norm * norm;
      }
      onLevel(Math.min(1, Math.sqrt(sumSq / buf.length) * 3.0));
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
  } catch {
    // Optional visual meter
  }
  return () => {
    cancelAnimationFrame(raf);
    ctx?.close().catch(() => {});
    onLevel(0);
  };
}

// fetch() cannot report upload progress, so the onboarding upload uses XHR.
function postWithUploadProgress(url, body, headers, onUploadProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', url);
    for (const [key, value] of Object.entries(headers)) xhr.setRequestHeader(key, value);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onUploadProgress(e.loaded / e.total);
    };
    xhr.upload.onload = () => onUploadProgress(1);
    xhr.onload = () =>
      resolve({ ok: xhr.status >= 200 && xhr.status < 300, status: xhr.status, text: xhr.responseText });
    xhr.onerror = () => reject(new Error('Network error while uploading the clip.'));
    xhr.send(body);
  });
}

function formatClock(sec) {
  const safe = Math.max(0, sec);
  const mins = String(Math.floor(safe / 60)).padStart(2, '0');
  const secs = String(Math.floor(safe % 60)).padStart(2, '0');
  return `${mins}:${secs}`;
}

export function initTwinStudio({ getHeaders, getToken, setToken, getKnownTwinIds, onTwinCreated }) {
  const openBtn = document.getElementById('open-twin-studio');
  const dialog = document.getElementById('twin-dialog');
  const closeBtn = document.getElementById('close-twin-dialog');
  const form = document.getElementById('twin-onboard-form');
  const subjectInput = document.getElementById('twin-subject-name');
  const studioTokenInput = document.getElementById('twin-studio-token');
  const fileInput = document.getElementById('twin-video-file');
  const previewVideo = document.getElementById('recorder-preview');
  const startRecBtn = document.getElementById('start-rec-btn');
  const recordPhaseBtn = document.getElementById('record-phase-btn');
  const nextPhaseBtn = document.getElementById('next-phase-btn');
  const stopRecBtn = document.getElementById('stop-rec-btn');
  const phasePills = [...document.querySelectorAll('#phase-stepper .phase-pill')];
  const phaseLabelEl = document.getElementById('teleprompter-phase');
  const scriptEl = document.getElementById('teleprompter-script');
  const timerEl = document.getElementById('rec-timer');
  const micMeterEl = document.getElementById('rec-mic-level');
  const clipBannerEl = document.getElementById('clip-summary-banner');
  const statusEl = document.getElementById('twin-upload-status');
  const submitBtn = document.getElementById('onboard-submit-btn');
  const progressEl = document.getElementById('twin-upload-progress');

  if (!openBtn || !dialog) return;

  installDialogClosedByFallback(dialog);

  let stream = null;
  let recorder = null;
  let chunks = [];
  let recordedBlob = null;
  let recordedDurationSec = 0;
  let consentEndSec = null;
  let speechEndSec = null;
  let hindiStartSec = null;
  let phaseBlobs = [null, null, null];
  let phaseDurations = [0, 0, 0];
  let phaseCompleted = [false, false, false];
  let recordMode = 'full';
  let singlePhaseIdx = 0;
  let currentPhase = 0;
  let timerId = 0;
  let recStartMs = 0;
  let stopMeter = null;
  let peakMicLevel = 0;
  let sessionSeq = 0;
  let playbackUrl = '';

  function clearPlayback() {
    if (playbackUrl) URL.revokeObjectURL(playbackUrl);
    playbackUrl = '';
    if (!previewVideo) return;
    previewVideo.removeAttribute('src');
    previewVideo.load();
    previewVideo.controls = false;
    previewVideo.muted = true;
    previewVideo.autoplay = true;
  }

  // Review the recorded or chosen clip (with sound) before uploading it.
  function showPlayback(blob) {
    clearPlayback();
    if (!previewVideo || !blob) return;
    playbackUrl = URL.createObjectURL(blob);
    previewVideo.autoplay = false;
    previewVideo.muted = false;
    previewVideo.controls = true;
    previewVideo.src = playbackUrl;
  }

  // Returns false (and flags the field) when the name maps to a twin that already exists.
  function checkDuplicateName() {
    if (!subjectInput) return true;
    const name = subjectInput.value.trim();
    const twinId = twinIdFromName(name);
    if (!name || !getKnownTwinIds?.().has(twinId)) return true;
    subjectInput.setCustomValidity(`A twin named "${twinId}" already exists. Choose a different name.`);
    subjectInput.reportValidity();
    setStatusText(`A twin named "${twinId}" already exists. Choose a different display name.`, {
      isError: true,
    });
    return false;
  }

  function renderPhaseUI() {
    const phase = PHASES[currentPhase] || PHASES[0];
    const displayName = subjectInput?.value.trim() || '';
    const isRecording = Boolean(recorder && recorder.state === 'recording');

    if (phaseLabelEl) phaseLabelEl.textContent = phase.title;
    if (scriptEl) scriptEl.textContent = phase.buildScript(displayName);

    phasePills.forEach((pill, idx) => {
      const done = phaseCompleted[idx] || (isRecording && recordMode === 'full' && idx < currentPhase);
      pill.classList.toggle('is-done', done);
      if (idx === currentPhase) {
        pill.setAttribute('aria-current', 'step');
      } else {
        pill.removeAttribute('aria-current');
      }
    });

    if (recordPhaseBtn) {
      const hasAnyRecording = Boolean(recordedBlob) || phaseBlobs.some(Boolean);
      recordPhaseBtn.hidden = isRecording || (currentPhase === 0 && !hasAnyRecording);
      recordPhaseBtn.textContent = phase.recordLabel;
    }

    if (nextPhaseBtn) {
      if (isRecording && recordMode === 'full' && phase.nextLabel) {
        nextPhaseBtn.hidden = false;
        nextPhaseBtn.textContent = phase.nextLabel;
      } else {
        nextPhaseBtn.hidden = true;
      }
    }

    if (stopRecBtn && isRecording) {
      stopRecBtn.textContent =
        recordMode === 'single'
          ? `Save Phase ${singlePhaseIdx + 1} Clip`
          : currentPhase === PHASES.length - 1
            ? 'Finish & Save Recording'
            : 'Stop Recording';
    }
  }

  function releaseMedia() {
    stopMeter?.();
    stopMeter = null;
    if (stream) {
      for (const track of stream.getTracks()) track.stop();
      stream = null;
    }
    if (previewVideo) previewVideo.srcObject = null;
    clearPlayback();
  }

  function stopCameraAndTimer({ invalidateSession = false } = {}) {
    if (invalidateSession) {
      sessionSeq += 1;
    }
    if (timerId) {
      clearInterval(timerId);
      timerId = 0;
    }
    if (recorder && recorder.state !== 'inactive') {
      recorder.stop();
      if (invalidateSession) releaseMedia();
      return;
    }
    releaseMedia();
  }

  function updateClipSummary(text) {
    if (!clipBannerEl) return;
    if (!text) {
      clipBannerEl.hidden = true;
      clipBannerEl.textContent = '';
      return;
    }
    clipBannerEl.textContent = text;
    clipBannerEl.hidden = false;
  }

  function refreshRecordedSummary() {
    const parts = [];
    if (recordedBlob) {
      const fullDetails =
        consentEndSec !== null && speechEndSec !== null
          ? ` · Consent ${consentEndSec.toFixed(1)}s · Speech ${speechEndSec.toFixed(1)}s`
          : '';
      parts.push(
        `Main clip: ${(recordedBlob.size / (1024 * 1024)).toFixed(2)} MB (${recordedDurationSec.toFixed(1)}s${fullDetails})`,
      );
    }
    phaseBlobs.forEach((blob, idx) => {
      if (blob) {
        parts.push(`Phase ${idx + 1} (${phaseDurations[idx].toFixed(1)}s)`);
      }
    });
    updateClipSummary(parts.join(' · '));
  }

  function setStatusText(text, { isError = false } = {}) {
    if (!statusEl) return;
    statusEl.classList.toggle('is-error', isError);
    statusEl.textContent = text;
  }

  function resetStudioState() {
    stopCameraAndTimer({ invalidateSession: true });
    recorder = null;
    chunks = [];
    recordedBlob = null;
    recordedDurationSec = 0;
    consentEndSec = null;
    speechEndSec = null;
    hindiStartSec = null;
    phaseBlobs = [null, null, null];
    phaseDurations = [0, 0, 0];
    phaseCompleted = [false, false, false];
    recordMode = 'full';
    singlePhaseIdx = 0;
    currentPhase = 0;
    peakMicLevel = 0;
    if (fileInput) fileInput.value = '';
    if (timerEl) timerEl.textContent = '00:00';
    if (startRecBtn) {
      startRecBtn.disabled = false;
      startRecBtn.textContent = 'Start Camera & Record';
    }
    if (recordPhaseBtn) {
      recordPhaseBtn.disabled = false;
      recordPhaseBtn.hidden = true;
    }
    if (nextPhaseBtn) nextPhaseBtn.hidden = true;
    if (stopRecBtn) {
      stopRecBtn.disabled = true;
      stopRecBtn.textContent = 'Stop Recording';
    }
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.textContent = 'Build Digital Twin';
    }
    if (studioTokenInput && getToken) {
      studioTokenInput.value = getToken() || '';
    }
    updateClipSummary('');
    setStatusText('');
    renderPhaseUI();
  }

  function advanceToPhase(nextIdx, { fromTimer = false } = {}) {
    const elapsed = recStartMs ? (performance.now() - recStartMs) / 1000 : 0;
    const isRecording = Boolean(recorder && recorder.state === 'recording');

    if (isRecording && recordMode === 'single') {
      return;
    }

    if (isRecording && nextIdx === 1 && consentEndSec === null) {
      consentEndSec = Math.max(2.0, Number(elapsed.toFixed(2)));
    } else if (isRecording && nextIdx === 2 && speechEndSec === null) {
      if (consentEndSec === null) consentEndSec = Math.max(2.0, Number((elapsed * 0.4).toFixed(2)));
      speechEndSec = Math.max(consentEndSec + 1.5, Number(elapsed.toFixed(2)));
      if (speechEndSec - consentEndSec >= 8.0) {
        hindiStartSec = Number((consentEndSec + (speechEndSec - consentEndSec) * 0.5).toFixed(2));
      }
    }

    if (isRecording && nextIdx >= PHASES.length) {
      stopCameraAndTimer({ invalidateSession: false });
      return;
    }

    currentPhase = Math.max(0, Math.min(PHASES.length - 1, nextIdx));
    if (!isRecording && phaseBlobs[currentPhase]) {
      showPlayback(phaseBlobs[currentPhase]);
    } else if (!isRecording && recordedBlob && currentPhase === 0) {
      showPlayback(recordedBlob);
    }
    renderPhaseUI();
    if (isRecording && !fromTimer && statusEl) {
      setStatusText(`Moved to ${PHASES[currentPhase].title}.`);
    }
  }

  async function beginCapture({ mode, phaseIdx }) {
    if (!checkDuplicateName()) {
      subjectInput?.focus();
      return;
    }
    const captureToken = (sessionSeq += 1);
    recordMode = mode;
    singlePhaseIdx = phaseIdx;
    try {
      releaseMedia();
      if (mode === 'full') {
        recordedBlob = null;
        recordedDurationSec = 0;
        consentEndSec = null;
        speechEndSec = null;
        hindiStartSec = null;
        phaseBlobs = [null, null, null];
        phaseDurations = [0, 0, 0];
        phaseCompleted = [false, false, false];
        currentPhase = 0;
      } else {
        currentPhase = phaseIdx;
        phaseBlobs[phaseIdx] = null;
        phaseDurations[phaseIdx] = 0;
        phaseCompleted[phaseIdx] = false;
      }
      if (fileInput) fileInput.value = '';
      chunks = [];
      peakMicLevel = 0;
      refreshRecordedSummary();

      stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      if (captureToken !== sessionSeq) {
        releaseMedia();
        return;
      }
      previewVideo.srcObject = stream;
      stopMeter = startLevelMeter(stream, (level) => {
        peakMicLevel = Math.max(peakMicLevel, level);
        if (micMeterEl) micMeterEl.value = level;
      });

      const recOptions = MediaRecorder.isTypeSupported('video/webm;codecs=vp8,opus')
        ? { mimeType: 'video/webm;codecs=vp8,opus', videoBitsPerSecond: 6_000_000 }
        : { videoBitsPerSecond: 6_000_000 };
      const activeRecorder = new MediaRecorder(stream, recOptions);
      recorder = activeRecorder;

      activeRecorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunks.push(e.data);
      };
      activeRecorder.onstop = () => {
        if (captureToken !== sessionSeq) return;
        const elapsed = recStartMs ? (performance.now() - recStartMs) / 1000 : 0;
        const dur = Number(elapsed.toFixed(2));
        const blob = new Blob(chunks, { type: activeRecorder.mimeType || 'video/webm' });
        releaseMedia();
        showPlayback(blob);

        if (startRecBtn) {
          startRecBtn.disabled = false;
          startRecBtn.textContent = recordedBlob || mode === 'full' ? 'Re-Record Clip' : 'Start Camera & Record';
        }
        if (recordPhaseBtn) recordPhaseBtn.disabled = false;
        if (stopRecBtn) {
          stopRecBtn.disabled = true;
          stopRecBtn.textContent = 'Stop Recording';
        }
        if (submitBtn) submitBtn.disabled = false;

        const requiresAudio = mode === 'full' || phaseIdx !== 2;
        if (requiresAudio && peakMicLevel < 0.015) {
          if (mode === 'full') recordedBlob = null;
          refreshRecordedSummary();
          renderPhaseUI();
          setStatusText(
            'Warning: Mic stayed silent during recording. Check mic permissions/input and record again.',
            { isError: true },
          );
          return;
        }

        if (mode === 'full') {
          recordedDurationSec = dur;
          recordedBlob = blob;
          phaseCompleted[0] = true;
          if (currentPhase >= 1) phaseCompleted[1] = true;
          if (currentPhase >= 2 && speechEndSec !== null && dur >= speechEndSec + 1.5) {
            phaseCompleted[2] = true;
          }
          refreshRecordedSummary();
          renderPhaseUI();
          setStatusText('Recording saved. Play it back above, or click Phase 3 (Pose) to refine pose before building.');
        } else {
          phaseBlobs[phaseIdx] = blob;
          phaseDurations[phaseIdx] = dur;
          phaseCompleted[phaseIdx] = true;
          refreshRecordedSummary();
          renderPhaseUI();
          setStatusText(
            `Phase ${phaseIdx + 1} clip saved (${dur.toFixed(1)}s). Record remaining steps or click Build Digital Twin.`,
          );
        }
      };

      activeRecorder.start(500);
      recStartMs = performance.now();
      if (startRecBtn) startRecBtn.disabled = true;
      if (recordPhaseBtn) recordPhaseBtn.disabled = true;
      if (stopRecBtn) stopRecBtn.disabled = false;
      if (submitBtn) submitBtn.disabled = true;
      renderPhaseUI();
      setStatusText(
        mode === 'full'
          ? 'Recording Phase 1... Read the consent sentence, then click Next.'
          : `Recording ${PHASES[phaseIdx].title}... Click Save Phase ${phaseIdx + 1} Clip when finished.`,
      );

      timerId = setInterval(() => {
        const currentElapsed = (performance.now() - recStartMs) / 1000;
        if (timerEl) timerEl.textContent = formatClock(currentElapsed);
        if (mode === 'full') {
          const phase = PHASES[currentPhase];
          if (phase?.autoAdvanceAfterSec && currentElapsed >= phase.autoAdvanceAfterSec) {
            advanceToPhase(currentPhase + 1, { fromTimer: true });
          }
        }
      }, 250);
    } catch (err) {
      releaseMedia();
      if (startRecBtn) startRecBtn.disabled = false;
      if (recordPhaseBtn) recordPhaseBtn.disabled = false;
      if (stopRecBtn) stopRecBtn.disabled = true;
      if (submitBtn) submitBtn.disabled = false;
      renderPhaseUI();
      setStatusText(`Camera/mic error: ${err.message || err}`, { isError: true });
    }
  }

  subjectInput?.addEventListener('input', () => {
    if (subjectInput.value.trim()) subjectInput.setCustomValidity('');
    if (currentPhase === 0) renderPhaseUI();
  });

  subjectInput?.addEventListener('blur', checkDuplicateName);

  studioTokenInput?.addEventListener('input', () => {
    setToken?.(studioTokenInput.value);
  });

  phasePills.forEach((pill) => {
    pill.addEventListener('click', () => {
      const targetPhase = Number(pill.dataset.phase || '0');
      advanceToPhase(targetPhase, { fromTimer: false });
    });
  });

  nextPhaseBtn?.addEventListener('click', () => {
    if (currentPhase < PHASES.length - 1) {
      advanceToPhase(currentPhase + 1, { fromTimer: false });
    } else {
      stopCameraAndTimer({ invalidateSession: false });
    }
  });

  openBtn.addEventListener('click', () => {
    resetStudioState();
    dialog.showModal();
  });

  closeBtn?.addEventListener('click', () => {
    dialog.close('cancel');
  });

  dialog.addEventListener('close', () => {
    stopCameraAndTimer({ invalidateSession: true });
    dialog.returnValue = '';
  });

  fileInput?.addEventListener('change', () => {
    const file = fileInput.files?.[0];
    if (!file) {
      if (!recordedBlob && !phaseBlobs.some(Boolean)) updateClipSummary('');
      return;
    }
    recordedBlob = null;
    phaseBlobs = [null, null, null];
    showPlayback(file);
    updateClipSummary(
      `Selected file: ${file.name} (${(file.size / (1024 * 1024)).toFixed(2)} MB)`,
    );
    setStatusText('');
  });

  startRecBtn?.addEventListener('click', () => {
    beginCapture({ mode: 'full', phaseIdx: 0 });
  });

  recordPhaseBtn?.addEventListener('click', () => {
    beginCapture({ mode: 'single', phaseIdx: currentPhase });
  });

  stopRecBtn?.addEventListener('click', () => {
    stopCameraAndTimer({ invalidateSession: false });
  });

  form?.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (recorder && recorder.state === 'recording') {
      setStatusText('Finish or stop the current recording before building your twin.', {
        isError: true,
      });
      return;
    }

    const subjectName = subjectInput?.value.trim() || '';
    if (!subjectName) {
      subjectInput?.setCustomValidity('Enter a display name for your Digital Twin.');
      subjectInput?.reportValidity();
      subjectInput?.focus();
      setStatusText('Please enter a Twin Display Name first.', { isError: true });
      return;
    }
    if (!checkDuplicateName()) {
      subjectInput?.focus();
      return;
    }

    const uploadedFile = fileInput?.files?.[0];
    const primaryBlob = uploadedFile || phaseBlobs[0] || recordedBlob;
    if (!primaryBlob) {
      const msg =
        phaseBlobs[1] || phaseBlobs[2]
          ? 'Phase 1 (Spoken Consent) is required before building your twin.'
          : 'Record a 3-phase clip or upload a video before building.';
      setStatusText(msg, { isError: true });
      startRecBtn?.focus();
      return;
    }

    if (studioTokenInput?.value.trim()) {
      setToken?.(studioTokenInput.value.trim());
    }

    submitBtn.disabled = true;
    submitBtn.textContent = 'Building Digital Twin...';
    if (progressEl) {
      progressEl.value = 0;
      progressEl.hidden = false;
    }
    setStatusText('Step 1 of 2: Uploading clip…');
    let building = false;

    try {
      const fd = new FormData();
      fd.append('subject_name', subjectName);
      fd.append('video', primaryBlob, uploadedFile?.name || 'consent_recording.webm');

      if (!uploadedFile) {
        if (phaseBlobs[0] && phaseBlobs[1]) {
          fd.append('speech_video', phaseBlobs[1], 'speech_recording.webm');
        }
        if (phaseBlobs[2]) {
          fd.append('pose_video', phaseBlobs[2], 'pose_recording.webm');
        }
        if (
          !phaseBlobs[0] &&
          recordedBlob &&
          consentEndSec !== null &&
          speechEndSec !== null &&
          consentEndSec >= 2.0 &&
          speechEndSec >= consentEndSec + 1.0 &&
          (recordedDurationSec >= speechEndSec + 1.0 || Boolean(phaseBlobs[2]))
        ) {
          fd.append('consent_end', String(consentEndSec));
          fd.append('speech_end', String(speechEndSec));
          if (hindiStartSec !== null) {
            fd.append('hindi_start', String(hindiStartSec));
          }
        }
      }

      const headers = getHeaders ? getHeaders() : {};
      const resp = await postWithUploadProgress('/api/twins/onboard', fd, headers, (fraction) => {
        if (building) return;
        if (progressEl) progressEl.value = fraction;
        if (fraction >= 1) {
          building = true;
          progressEl?.removeAttribute('value'); // indeterminate while the server works
          setStatusText('Step 2 of 2: Verifying consent & building your twin… this can take a minute.');
        }
      });
      const rawText = resp.text;
      let data = {};
      try {
        data = rawText ? JSON.parse(rawText) : {};
      } catch {
        data = { detail: rawText };
      }
      if (!resp.ok) {
        throw new Error(data.detail || `HTTP ${resp.status}`);
      }
      updateClipSummary(
        `Twin "${data.twin.subject_name}" created (${data.twin.total_duration_sec}s)!`,
      );
      setStatusText('Twin ready! Closing studio and selecting your new Twin...');
      onTwinCreated?.(data.twin);
      dialog.close('created');
    } catch (err) {
      setStatusText(`Onboarding failed: ${err.message || err}`, { isError: true });
    } finally {
      if (progressEl) progressEl.hidden = true;
      submitBtn.disabled = false;
      submitBtn.textContent = 'Build Digital Twin';
    }
  });
}
