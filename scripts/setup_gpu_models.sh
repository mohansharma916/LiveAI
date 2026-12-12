#!/usr/bin/env bash
set -euo pipefail

# Bootstrap Linux CUDA GPU dependencies & model checkpoints for Live AI Human.
# Usage:
#   ./scripts/setup_gpu_models.sh flashhead   # SoulX-FlashHead Model_Lite (Apache 2.0, up to 96 FPS on 4090)
#   ./scripts/setup_gpu_models.sh musetalk    # MuseTalk 1.5 (MIT, 30+ FPS latent inpainting)
#   ./scripts/setup_gpu_models.sh tts         # Isolated Chatterbox-Turbo GPU TTS venv (MIT)
#   ./scripts/setup_gpu_models.sh all

MODE="${1:-all}"
mkdir -p third_party models

install_flashhead() {
  echo "[1/3] Cloning SoulX-FlashHead (Apache 2.0)..."
  if [ ! -d "third_party/SoulX-FlashHead" ]; then
    git clone --depth 1 https://github.com/Soul-AILab/SoulX-FlashHead.git third_party/SoulX-FlashHead
  fi
  echo "Downloading SoulX-FlashHead-1_3B + wav2vec2-base-960h via huggingface_hub..."
  uv run python - <<'PY'
from huggingface_hub import snapshot_download
snapshot_download("Soul-AILab/SoulX-FlashHead-1_3B", local_dir="models/SoulX-FlashHead-1_3B")
snapshot_download("facebook/wav2vec2-base-960h", local_dir="models/wav2vec2-base-960h")
PY
}

install_musetalk() {
  echo "[2/3] Cloning MuseTalk 1.5 (MIT)..."
  if [ ! -d "third_party/MuseTalk" ]; then
    git clone --depth 1 https://github.com/TMElyralab/MuseTalk.git third_party/MuseTalk
  fi
  echo "Download MuseTalk v1.5 weights inside third_party/MuseTalk using its download_weights script:"
  echo "  cd third_party/MuseTalk && bash download_weights.sh"
}

install_tts() {
  echo "[3/3] Syncing isolated GPU TTS environment (Chatterbox-Turbo, MIT)..."
  uv --project services/tts_server sync
}

case "$MODE" in
  flashhead) install_flashhead ;;
  musetalk) install_musetalk ;;
  tts) install_tts ;;
  all)
    install_flashhead
    install_musetalk
    install_tts
    ;;
  *)
    echo "Unknown mode: $MODE (use flashhead | musetalk | tts | all)" >&2
    exit 1
    ;;
esac

echo "GPU model bootstrap step complete."
