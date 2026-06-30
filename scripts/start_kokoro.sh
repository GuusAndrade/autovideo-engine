#!/usr/bin/env bash
# Sobe Kokoro-FastAPI (CPU) para narração local gratuita.
# API OpenAI-compatible em http://127.0.0.1:8880
set -euo pipefail

PORT="${KOKORO_PORT:-8880}"
IMAGE="${KOKORO_DOCKER_IMAGE:-ghcr.io/remsky/kokoro-fastapi-cpu:latest}"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker não encontrado. Instale Docker Desktop: https://www.docker.com/products/docker-desktop/"
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "Docker não está rodando. Abra Docker Desktop / OrbStack e tente novamente."
  exit 1
fi

if docker ps --format '{{.Names}}' | grep -q '^kokoro-fastapi$'; then
  echo "Kokoro já está rodando (container kokoro-fastapi)."
  echo "API: http://127.0.0.1:${PORT}"
  exit 0
fi

echo "Iniciando Kokoro-FastAPI (CPU) na porta ${PORT}..."
docker run -d --rm \
  --name kokoro-fastapi \
  -p "${PORT}:8880" \
  "$IMAGE"

echo "Aguardando API..."
for _ in $(seq 1 30); do
  if curl -sf "http://127.0.0.1:${PORT}/v1/models" >/dev/null 2>&1; then
    echo "✓ Kokoro pronto: http://127.0.0.1:${PORT}"
    echo "  Docs: http://127.0.0.1:${PORT}/docs"
    echo "  Configure no .env: KOKORO_TTS_URL=http://127.0.0.1:${PORT}/v1/audio/speech"
    exit 0
  fi
  sleep 2
done

echo "Timeout aguardando Kokoro. Verifique: docker logs kokoro-fastapi"
exit 1
