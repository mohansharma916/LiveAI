import { FaceLandmarker } from '@mediapipe/tasks-vision';
// Served by Vite from the installed package, so the WASM always matches the JS version (no CDN).
import wasmLoaderPath from '@mediapipe/tasks-vision/vision_wasm_internal.js?url';
import wasmBinaryPath from '@mediapipe/tasks-vision/vision_wasm_internal.wasm?url';

// Vendored from storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/
const MODEL_URL = '/mediapipe/face_landmarker.task';

function scoreMap(categories) {
  const out = Object.create(null);
  for (const item of categories) {
    out[item.categoryName] = item.score;
  }
  return out;
}

export function summarizeBlendshapes(categories) {
  const s = scoreMap(categories);
  const smile = ((s.mouthSmileLeft ?? 0) + (s.mouthSmileRight ?? 0)) / 2;
  const browDown = ((s.browDownLeft ?? 0) + (s.browDownRight ?? 0)) / 2;
  const browUp = s.browInnerUp ?? 0;
  const lookAway = Math.max(
    s.eyeLookOutLeft ?? 0,
    s.eyeLookOutRight ?? 0,
    s.eyeLookInLeft ?? 0,
    s.eyeLookInRight ?? 0
  );

  const labels = [];
  if (smile > 0.38) labels.push('smiling/warm');
  if (browDown > 0.35) labels.push('furrowed/concerned');
  if (browUp > 0.38 && browDown < 0.25) labels.push('curious/surprised');
  if (lookAway > 0.45) labels.push('glancing away');
  if (labels.length === 0) labels.push('attentive/neutral');
  return labels.join(', ');
}

export class LocalBlendshapeSensor {
  constructor(onSummary) {
    this.onSummary = onSummary;
    this.landmarker = null;
    this.stream = null;
    this.videoEl = null;
    this.rafId = 0;
    this.lastEmitMs = 0;
    this.lastVideoTime = -1;
  }

  async start() {
    if (!this.landmarker) {
      // SIMD build only: every browser that runs this app (Chrome 91+, Safari 16.4+, Firefox 89+) has Wasm SIMD.
      this.landmarker = await FaceLandmarker.createFromOptions({ wasmLoaderPath, wasmBinaryPath }, {
        baseOptions: { modelAssetPath: MODEL_URL, delegate: 'GPU' },
        runningMode: 'VIDEO',
        numFaces: 1,
        outputFaceBlendshapes: true,
      });
    }

    this.stream = await navigator.mediaDevices.getUserMedia({
      video: { width: 320, height: 240 },
      audio: false,
    });
    this.videoEl = document.createElement('video');
    this.videoEl.muted = true;
    this.videoEl.playsInline = true;
    this.videoEl.srcObject = this.stream;
    await this.videoEl.play();

    const tick = () => {
      if (!this.videoEl || !this.landmarker) return;
      const now = performance.now();
      if (this.videoEl.currentTime !== this.lastVideoTime && now - this.lastEmitMs >= 500) {
        this.lastVideoTime = this.videoEl.currentTime;
        this.lastEmitMs = now;
        const result = this.landmarker.detectForVideo(this.videoEl, now);
        if (result.faceBlendshapes?.length) {
          this.onSummary(summarizeBlendshapes(result.faceBlendshapes[0].categories));
        }
      }
      this.rafId = requestAnimationFrame(tick);
    };
    this.rafId = requestAnimationFrame(tick);
  }

  stop() {
    if (this.rafId) {
      cancelAnimationFrame(this.rafId);
      this.rafId = 0;
    }
    if (this.stream) {
      for (const track of this.stream.getTracks()) track.stop();
      this.stream = null;
    }
    this.videoEl = null;
  }
}
