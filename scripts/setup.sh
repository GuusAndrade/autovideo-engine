#!/usr/bin/env bash
# Setup do Autovideo-Engine — funciona SEM sudo no usuário normal.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "═══════════════════════════════════════════"
echo "  Autovideo-Engine — Setup"
echo "═══════════════════════════════════════════"

# ── 1. Python venv ───────────────────────────────────────────────────────────
if [[ ! -d ".venv" ]]; then
  echo "→ Criando ambiente virtual (.venv)..."
  python3 -m venv .venv
else
  echo "→ Ambiente virtual já existe."
fi

# shellcheck disable=SC1091
source .venv/bin/activate

echo "→ Python: $(python --version)"

# ── 2. Dependências Python ─────────────────────────────────────────────────────
echo "→ Instalando dependências Python..."
pip install --upgrade pip
pip install -r requirements.txt

# imageio-ffmpeg baixa um binário FFmpeg dentro do venv (não precisa de brew)
FFMPEG_VENV="$(python -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())" 2>/dev/null || true)"
if [[ -n "$FFMPEG_VENV" && -f "$FFMPEG_VENV" ]]; then
  echo "→ FFmpeg via imageio-ffmpeg: OK"
  echo "  $FFMPEG_VENV"
else
  echo "⚠ FFmpeg via imageio-ffmpeg não encontrado — verifique a instalação."
fi

# ── 3. Arquivo .env ───────────────────────────────────────────────────────────
if [[ ! -f ".env" ]]; then
  cp .env.example .env
  echo "→ Arquivo .env criado a partir de .env.example"
  echo "  Edite .env e preencha PEXELS_API_KEY e OPENAI_API_KEY"
else
  echo "→ Arquivo .env já existe."
fi

# ── 4. Pastas de trabalho ────────────────────────────────────────────────────
mkdir -p temp_clips cache output

# ── 5. Editly (opcional — transições GL) ───────────────────────────────────
if command -v npm &>/dev/null; then
  echo "→ Editly (opcional): rode ./scripts/install_editly.sh para transições GL"
else
  echo "⚠ npm não encontrado — Editly indisponível (fallback FFmpeg crossfade)"
fi

echo ""
echo "═══════════════════════════════════════════"
echo "  Setup concluído!"
echo "═══════════════════════════════════════════"
echo ""
echo "Próximos passos:"
echo "  1. Edite o .env com suas chaves de API"
echo "  2. Ative o ambiente:  source .venv/bin/activate"
echo "  3. Valide:           ./scripts/verify.sh"
echo "  4. Rode um preview:  python -m autovideo_engine.main --preview --audio SEU_AUDIO.mp3 --script SEU_ROTEIRO.txt"
echo ""
