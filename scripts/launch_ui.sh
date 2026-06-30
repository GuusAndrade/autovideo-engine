#!/usr/bin/env bash
# Abre a interface web do Autovideo Engine
cd "$(dirname "$0")/.."
exec .venv/bin/python -m autovideo_engine.ui.app
