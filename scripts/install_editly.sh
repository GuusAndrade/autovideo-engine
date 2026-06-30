#!/usr/bin/env bash
# Instala Editly (transições GL) — sem sudo.
# Estratégia: 1) npm direto (Node 20 tem binário canvas)  2) brew mínimo sem librsvg
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "═══════════════════════════════════════════"
echo "  Autovideo-Engine — Editly"
echo "═══════════════════════════════════════════"

if ! command -v node &>/dev/null; then
  echo "✗ Node.js não encontrado. Instale LTS 20.x em https://nodejs.org"
  exit 1
fi

if ! command -v npm &>/dev/null; then
  echo "✗ npm não encontrado."
  exit 1
fi

NODE_MAJOR="$(node -p "process.versions.node.split('.')[0]")"
echo "→ Node: $(node --version)"
echo "→ npm:  $(npm --version)"

try_npm_install() {
  echo "→ npm install (editly)..."
  if npm install 2>&1; then
    [[ -x "node_modules/.bin/editly" ]]
  else
    return 1
  fi
}

if [[ "$NODE_MAJOR" -ge 23 ]]; then
  echo ""
  echo "⚠ Node $NODE_MAJOR — tentando npm install; se falhar, use Node 20 LTS:"
  echo "  curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash"
  echo "  source ~/.zshrc && nvm install 20 && nvm use 20"
  echo "  ./scripts/install_editly.sh"
  echo ""
fi

# Caminho rápido: canvas pré-compilado (funciona na maioria dos casos com Node 18–22)
if try_npm_install; then
  echo ""
  echo "✓ Editly instalado (sem compilar canvas): $ROOT/node_modules/.bin/editly"
  exit 0
fi

echo ""
echo "→ npm falhou — tentando libs nativas mínimas do canvas via Homebrew..."
echo "  (sem librsvg — evita 45 deps e compilação pesada)"

install_user_homebrew() {
  if [[ -x "$HOME/homebrew/bin/brew" ]]; then
    eval "$("$HOME/homebrew/bin/brew" shellenv)"
    return 0
  fi
  echo "→ Instalando Homebrew em ~/homebrew (sem sudo)..."
  mkdir -p "$HOME/homebrew"
  curl -fsSL https://github.com/Homebrew/brew/tarball/master | tar xz --strip-components=1 -C "$HOME/homebrew"
  eval "$("$HOME/homebrew/bin/brew" shellenv)"
}

activate_brew() {
  if [[ -n "${HOMEBREW_PREFIX:-}" && -x "${HOMEBREW_PREFIX}/bin/brew" ]]; then
    eval "$("${HOMEBREW_PREFIX}/bin/brew" shellenv)"
    return 0
  fi
  if [[ -x /opt/homebrew/bin/brew ]] && [[ -w /opt/homebrew ]]; then
    eval "$(/opt/homebrew/bin/brew shellenv)"
    return 0
  fi
  if [[ -x "$HOME/homebrew/bin/brew" ]]; then
    eval "$("$HOME/homebrew/bin/brew" shellenv)"
    return 0
  fi
  return 1
}

setup_canvas_deps() {
  # Mínimo para node-canvas — SEM librsvg (puxava gobject-introspection + CLT novo)
  local deps=(pkgconf cairo pango libpng jpeg giflib pixman)

  if command -v pkg-config &>/dev/null && pkg-config --exists cairo 2>/dev/null; then
    echo "✓ pkg-config + cairo já disponíveis"
    return 0
  fi

  if ! activate_brew; then
    install_user_homebrew
  elif [[ ! -w "${HOMEBREW_PREFIX:-/opt/homebrew}" ]]; then
    echo "⚠ /opt/homebrew não gravável — usando ~/homebrew"
    install_user_homebrew
  fi

  export HOMEBREW_NO_AUTO_UPDATE=1
  export HOMEBREW_NO_INSTALL_CLEANUP=1

  echo "→ brew install ${deps[*]}"
  if ! brew install "${deps[@]}"; then
    return 1
  fi

  export PKG_CONFIG_PATH="${HOMEBREW_PREFIX}/lib/pkgconfig:${PKG_CONFIG_PATH:-}"
  export LDFLAGS="-L${HOMEBREW_PREFIX}/lib ${LDFLAGS:-}"
  export CPPFLAGS="-I${HOMEBREW_PREFIX}/include ${CPPFLAGS:-}"

  command -v pkg-config &>/dev/null || command -v pkgconf &>/dev/null
}

if setup_canvas_deps && try_npm_install; then
  echo ""
  echo "✓ Editly instalado: $ROOT/node_modules/.bin/editly"
  if [[ -x "$HOME/homebrew/bin/brew" ]]; then
    echo ""
    echo "Dica — adicione ao ~/.zshrc:"
    echo '  eval "$($HOME/homebrew/bin/brew shellenv)"'
  fi
  exit 0
fi

echo ""
echo "═══════════════════════════════════════════"
echo "  Editly não instalou — mas o pipeline funciona!"
echo "═══════════════════════════════════════════"
echo ""
echo "Causa provável no seu Mac:"
echo "  • Command Line Tools desatualizadas (brew precisa compilar algumas libs)"
echo "  • Node 25 sem binário pronto do pacote canvas"
echo ""
echo "Opção A — Render AGORA (recomendado, sem Editly):"
echo "  python -m autovideo_engine.main --fast --quality --pro --no-editly \\"
echo "    --audio ./input/audio/SEU.mp3 --script ./input/scripts/SEU.txt"
echo ""
echo "Opção B — Editly via Node 20 (mais fácil que atualizar CLT):"
echo "  nvm install 20 && nvm use 20"
echo "  ./scripts/install_editly.sh"
echo ""
echo "Opção C — Atualizar Command Line Tools (pode precisar de admin/IT):"
echo "  Ajustes do Sistema → Geral → Atualização de Software"
echo "  ou: xcode-select --install"
echo ""
exit 1
