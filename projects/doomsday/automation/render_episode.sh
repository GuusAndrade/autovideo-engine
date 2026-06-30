#!/usr/bin/env bash
# Renderiza um episódio Doomsday Files pelo número (001, 002, ...) ou caminho JSON.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$ROOT"

EP="${1:-}"
if [[ -z "$EP" ]]; then
  echo "Uso: $0 <001|002|path/to/script.json> [--preview]"
  exit 1
fi

PREVIEW=""
EXTRA=()
shift || true
for arg in "$@"; do
  case "$arg" in
    --preview) PREVIEW="--preview --preview-duration 60" ;;
    --quality) EXTRA+=("--quality") ;;
    --skip-tts) EXTRA+=("--skip-tts") ;;
    --skip-download) EXTRA+=("--skip-download") ;;
    --skip-analysis) EXTRA+=("--skip-analysis") ;;
    --skip-subtitles) EXTRA+=("--skip-subtitles") ;;
  esac
done

if [[ -f "$EP" ]]; then
  SCRIPT="$EP"
  STEM="$(basename "$EP" .json)"
else
  # Aceita 001 ou 002_earth_stops_spinning
  MATCH="$(find projects/doomsday/scripts -name "${EP}*.json" ! -name '_*' | head -1)"
  if [[ -z "$MATCH" ]]; then
    echo "Episódio não encontrado: $EP"
    exit 1
  fi
  SCRIPT="$MATCH"
  STEM="$(basename "$SCRIPT" .json)"
fi

OUT="output/stock/doomsday_${STEM}.mp4"
mkdir -p output/stock

source .venv/bin/activate
python -m autovideo_engine.main \
  --channel stock \
  --tts kokoro \
  --script "$SCRIPT" \
  --output "$OUT" \
  $PREVIEW \
  ${EXTRA[@]+"${EXTRA[@]}"}

echo "✓ $OUT"
