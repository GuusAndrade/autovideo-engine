"""Pontuação e deduplicação de clipes Pexels."""

from __future__ import annotations

from typing import Any


def score_pexels_video(video: dict[str, Any], file_info: dict[str, Any]) -> float:
    """
    Pontua candidato — maior = melhor para documentário 1080p/4K.

    Prioriza resolução, duração útil (menos loop) e arquivo robusto.
    """
    width = file_info.get("width") or 0
    height = file_info.get("height") or 0
    pixels = width * height
    duration = float(video.get("duration") or 0)
    file_size = file_info.get("file_size") or file_info.get("size") or 0

    score = pixels / 1_000_000.0
    if width >= 3840:
        score += 3.0
    elif width >= 1920:
        score += 1.5
    if duration >= 15:
        score += 1.5
    elif duration >= 8:
        score += 0.8
    elif duration < 5:
        score -= 1.0
    if file_size and duration:
        # ~150 KB/s mínimo desejável para HD
        kbps_proxy = (file_size * 8) / max(duration, 1) / 1000
        if kbps_proxy >= 8000:
            score += 1.0
        elif kbps_proxy >= 4000:
            score += 0.5
        elif kbps_proxy < 1500:
            score -= 1.5
    return score


def min_bytes_for_clip(duration_sec: float | None, min_kbps: int = 2500) -> int:
    """Tamanho mínimo esperado pós-download (rejeita clipes ultra-comprimidos)."""
    duration = max(duration_sec or 8.0, 4.0)
    floor = 800_000  # 800 KB absoluto
    return max(floor, int(duration * min_kbps * 1000 / 8))
