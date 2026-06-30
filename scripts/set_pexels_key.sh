#!/usr/bin/env bash
# Configura a chave do Pexels sem expor no histórico do terminal.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$ROOT/.env"

if [[ ! -f "$ENV_FILE" ]]; then
  cp "$ROOT/.env.example" "$ENV_FILE"
fi

echo "Cole sua PEXELS_API_KEY e pressione Enter:"
read -r PEXELS_KEY

if [[ -z "$PEXELS_KEY" ]]; then
  echo "Chave vazia. Abortando."
  exit 1
fi

# Atualiza ou insere a chave no .env
if grep -q "^PEXELS_API_KEY=" "$ENV_FILE"; then
  sed -i '' "s|^PEXELS_API_KEY=.*|PEXELS_API_KEY=${PEXELS_KEY}|" "$ENV_FILE"
else
  echo "PEXELS_API_KEY=${PEXELS_KEY}" >> "$ENV_FILE"
fi

echo "✓ Chave salva em .env"
echo "  Rode: ./scripts/verify.sh"
