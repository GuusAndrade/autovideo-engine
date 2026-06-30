"""Remove fundo sólido (preto ou branco) de sprites Atlas preservando contorno interno."""

from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import Literal

import numpy as np
from PIL import Image

MatteMode = Literal["auto", "black", "white"]


def _border_mask(rgb: np.ndarray, mode: str, threshold: int) -> np.ndarray:
    if mode == "white":
        # JPEG: branco pode chegar ~245 nas bordas
        return np.all(rgb >= 255 - threshold, axis=2)
    return np.all(rgb <= threshold, axis=2)


def detect_matte_mode(rgb: np.ndarray, *, threshold: int, white_threshold: int) -> str:
    """Detecta fundo preto ou branco pelos cantos da imagem."""
    h, w = rgb.shape[:2]
    samples = [
        rgb[0, 0],
        rgb[0, w - 1],
        rgb[h - 1, 0],
        rgb[h - 1, w - 1],
        rgb[0, w // 2],
        rgb[h - 1, w // 2],
        rgb[h // 2, 0],
        rgb[h // 2, w - 1],
    ]
    black_hits = sum(1 for px in samples if np.all(px <= threshold))
    white_hits = sum(
        1 for px in samples if np.all(px >= 255 - white_threshold)
    )
    if white_hits >= 5:
        return "white"
    if black_hits >= 5:
        return "black"
    # Fallback: luminância média dos cantos
    corner_mean = float(np.mean([np.mean(px) for px in samples[:4]]))
    return "white" if corner_mean > 127 else "black"


def remove_border_background(
    src: Path,
    dest: Path,
    *,
    mode: MatteMode = "auto",
    threshold: int = 22,
    white_threshold: int = 35,
) -> Path:
    """
    Torna transparente o fundo sólido conectado às bordas.

    Suporta fundo preto (Google Flow) ou branco (download 2K direto).
    Contornos internos da mesma cor, cercados pelo personagem, permanecem.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)

    rgb = np.array(Image.open(src).convert("RGB"))
    resolved = (
        detect_matte_mode(rgb, threshold=threshold, white_threshold=white_threshold)
        if mode == "auto"
        else mode
    )

    stem = dest.stem
    if stem.endswith("_matte"):
        stem = stem[: -len("_matte")]
    elif "_matte_" in stem:
        stem = stem.split("_matte_")[0]
    dest = dest.with_name(f"{stem}_matte_{resolved}.png")

    if dest.exists() and dest.stat().st_mtime >= src.stat().st_mtime:
        return dest

    h, w = rgb.shape[:2]
    thr = white_threshold if resolved == "white" else threshold
    is_bg = _border_mask(rgb, resolved, thr)

    visited = np.zeros((h, w), dtype=bool)
    queue: deque[tuple[int, int]] = deque()

    for x in range(w):
        for y in (0, h - 1):
            if is_bg[y, x] and not visited[y, x]:
                visited[y, x] = True
                queue.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if is_bg[y, x] and not visited[y, x]:
                visited[y, x] = True
                queue.append((x, y))

    transparent = np.zeros((h, w), dtype=bool)
    while queue:
        x, y = queue.popleft()
        transparent[y, x] = True
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h and is_bg[ny, nx] and not visited[ny, nx]:
                visited[ny, nx] = True
                queue.append((nx, ny))

    alpha = np.where(transparent, 0, 255).astype(np.uint8)
    rgba = np.dstack([rgb, alpha])
    Image.fromarray(rgba, mode="RGBA").save(dest, optimize=True)
    return dest


def remove_border_black_background(
    src: Path,
    dest: Path,
    *,
    threshold: int = 22,
) -> Path:
    """Compat — força fundo preto."""
    return remove_border_background(src, dest, mode="black", threshold=threshold)
