#!/usr/bin/env bash
# Verifica se o ambiente está pronto para rodar o pipeline.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

ok()   { echo -e "${GREEN}✓${NC} $1"; }
warn() { echo -e "${YELLOW}⚠${NC} $1"; }
fail() { echo -e "${RED}✗${NC} $1"; ERRORS=$((ERRORS + 1)); }

ERRORS=0

echo "Verificando Autovideo-Engine..."
echo ""

# venv
if [[ -f ".venv/bin/activate" ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
  ok "Ambiente virtual (.venv)"
else
  fail "Ambiente virtual ausente — rode: ./scripts/setup.sh"
fi

# Python packages
for pkg in moviepy requests openai dotenv faster_whisper PIL imageio imageio_ffmpeg numpy edge_tts; do
  if python -c "import ${pkg//-/_}" 2>/dev/null; then
    ok "Pacote Python: $pkg"
  else
    fail "Pacote Python ausente: $pkg — rode: pip install -r requirements.txt"
  fi
done

# FFmpeg (sistema ou venv)
FFMPEG=""
if command -v ffmpeg &>/dev/null; then
  FFMPEG="$(command -v ffmpeg)"
  ok "FFmpeg no sistema: $FFMPEG"
elif [[ -n "${VIRTUAL_ENV:-}" ]]; then
  FFMPEG="$(python -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())" 2>/dev/null || true)"
  if [[ -n "$FFMPEG" && -f "$FFMPEG" ]]; then
    ok "FFmpeg via imageio-ffmpeg (venv): $FFMPEG"
  else
    fail "FFmpeg não encontrado"
  fi
else
  fail "FFmpeg não encontrado"
fi

# ImageMagick (opcional — legendas usam fallback sem ele)
if command -v convert &>/dev/null; then
  ok "ImageMagick: $(command -v convert) (legendas com método caption)"
else
  warn "ImageMagick não instalado — legendas usarão fallback (funciona, qualidade ok)"
fi

# .env
if [[ -f ".env" ]]; then
  ok "Arquivo .env existe"
  # shellcheck disable=SC1091
  source .env 2>/dev/null || true
  if [[ -n "${PEXELS_API_KEY:-}" && "${PEXELS_API_KEY}" != "your_pexels_api_key_here" ]]; then
    ok "PEXELS_API_KEY configurada"
  else
    warn "PEXELS_API_KEY não preenchida no .env"
  fi

  LLM_PROVIDER="${LLM_PROVIDER:-ollama}"
  if [[ "$LLM_PROVIDER" == "ollama" ]]; then
    ok "LLM: Ollama (grátis, local)"
    OLLAMA_URL="${OLLAMA_BASE_URL:-http://localhost:11434}"
    OLLAMA_MODEL="${OLLAMA_MODEL:-llama3.2}"
    if curl -sf "${OLLAMA_URL}/api/tags" &>/dev/null; then
      ok "Ollama rodando em ${OLLAMA_URL}"
      if curl -sf "${OLLAMA_URL}/api/tags" | grep -q "\"name\".*${OLLAMA_MODEL%%:*}"; then
        ok "Modelo Ollama: ${OLLAMA_MODEL}"
      else
        warn "Modelo '${OLLAMA_MODEL}' não encontrado — rode: ollama pull ${OLLAMA_MODEL}"
      fi
    else
      warn "Ollama não está rodando — instale em https://ollama.com e rode: ollama pull ${OLLAMA_MODEL}"
    fi
  elif [[ "$LLM_PROVIDER" == "openai" ]]; then
    if [[ -n "${OPENAI_API_KEY:-}" && "${OPENAI_API_KEY}" != "your_openai_api_key_here" ]]; then
      ok "OPENAI_API_KEY configurada"
    else
      warn "OPENAI_API_KEY não preenchida (necessária com LLM_PROVIDER=openai)"
    fi
  fi
else
  fail "Arquivo .env ausente — rode: cp .env.example .env"
fi

# CLI
if python -m autovideo_engine.main --help &>/dev/null; then
  ok "CLI autovideo_engine.main"
else
  fail "CLI não carrega — verifique erros acima"
fi

# Editly (opcional — --pro / --editly)
if [[ -x "node_modules/.bin/editly" ]]; then
  ok "Editly (transições GL): node_modules/.bin/editly"
elif command -v editly &>/dev/null; then
  ok "Editly global: $(command -v editly)"
else
  warn "Editly não instalado — --pro usará crossfade FFmpeg. Rode: ./scripts/install_editly.sh"
fi

# HyperFrames (canal eternal — motion GSAP)
if [[ -x "node_modules/.bin/hyperframes" ]]; then
  ok "HyperFrames: node_modules/.bin/hyperframes"
elif npx --yes hyperframes@0.6.114 --version &>/dev/null; then
  ok "HyperFrames via npx (hyperframes@0.6.114)"
else
  warn "HyperFrames indisponível — canal eternal usará Ken Burns. Rode: npm install --omit=optional"
fi

echo ""
if [[ "$ERRORS" -eq 0 ]]; then
  echo -e "${GREEN}Tudo pronto para rodar!${NC}"
  exit 0
else
  echo -e "${RED}$ERRORS problema(s) encontrado(s).${NC}"
  exit 1
fi
