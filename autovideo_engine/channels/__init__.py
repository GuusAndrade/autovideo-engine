"""Perfis de canal — carrega defaults por nicho (stock vs diálogo bíblico)."""

from __future__ import annotations

import json
from pathlib import Path

from autovideo_engine.config import Config

CHANNELS_DIR = Path(__file__).resolve().parent


def list_channels() -> list[str]:
    return sorted(p.stem for p in CHANNELS_DIR.glob("*.json") if p.stem != "__init__")


def load_channel_profile(channel_id: str) -> dict:
    path = CHANNELS_DIR / f"{channel_id}.json"
    if not path.exists():
        available = ", ".join(list_channels()) or "(nenhum)"
        raise ValueError(f"Canal '{channel_id}' não encontrado. Disponíveis: {available}")
    return json.loads(path.read_text(encoding="utf-8"))


def apply_channel_profile(config: Config, channel_id: str) -> str:
    """Aplica defaults do canal na Config. Retorna o tipo de pipeline."""
    profile = load_channel_profile(channel_id)
    config.channel_id = channel_id
    config.pipeline = profile.get("pipeline", "stock")

    defaults = profile.get("defaults", {})
    for key, value in defaults.items():
        if hasattr(config, key):
            if key.endswith("_dir") or key == "assets_dir":
                setattr(config, key, Path(value) if value else None)
            else:
                setattr(config, key, value)

    return config.pipeline
