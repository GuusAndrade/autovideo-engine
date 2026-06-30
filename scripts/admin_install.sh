#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════════════════════
# RODE ESTE SCRIPT COM O USUÁRIO ADMIN (ex: ifitservices)
# NÃO use sudo. NÃO use sudo brew — isso quebra o Homebrew.
#
# No terminal:
#   su - ifitservices          # ou faça login com o admin
#   bash /caminho/para/scripts/admin_install.sh
# ══════════════════════════════════════════════════════════════════════════════
set -euo pipefail

if ! command -v brew &>/dev/null; then
  echo "Homebrew não encontrado. Instale em https://brew.sh primeiro."
  exit 1
fi

echo "Instalando dependências de sistema via Homebrew (sem sudo)..."
brew install ffmpeg imagemagick

echo ""
echo "Opcional — fonte Bebas Neue para legendas:"
echo "  brew install --cask font-bebas-neue"
echo ""
echo "Concluído. Volte ao seu usuário normal e rode:"
echo "  cd $(dirname "$0")/.."
echo "  ./scripts/setup.sh"
echo "  ./scripts/verify.sh"
