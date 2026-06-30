"""Gera assets visuais leves (scanlines) sob demanda."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image


def ensure_scanlines_overlay(path: Path, width: int = 1920, height: int = 1080) -> Path:
    """Cria PNG semi-transparente com scanlines sutis."""
    if path.exists():
        return path

    path.parent.mkdir(parents=True, exist_ok=True)
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[::3, :, 3] = 18  # linhas escuras a cada 3 px, alpha baixo
    Image.fromarray(rgba, mode="RGBA").save(path)
    return path
