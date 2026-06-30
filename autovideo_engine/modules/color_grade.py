"""Presets de cor — inclui look para canal Encontros Eternos."""

from __future__ import annotations

PRESETS: dict[str, str] = {
    "documentary_dark": (
        "eq=contrast=1.08:brightness=-0.03:saturation=0.90:gamma=1.04,"
        "colorbalance=rs=-0.02:gs=0.00:bs=0.04"
    ),
    "eternal_warm": (
        "eq=contrast=1.10:brightness=-0.04:saturation=0.85:gamma=1.05,"
        "colorbalance=rs=0.03:gs=0.01:bs=-0.02,"
        "vignette=angle=PI/4:mode=forward"
    ),
    "neutral": "eq=contrast=1.05:brightness=-0.01:saturation=0.95",
}


def get_color_filter(enabled: bool, preset: str = "documentary_dark") -> str | None:
    if not enabled:
        return None
    return PRESETS.get(preset, PRESETS["documentary_dark"])
