#!/usr/bin/env python3
"""Teste de composição Atlas: cenário + personagem com matte real."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from autovideo_engine.config import Config
from autovideo_engine.modules.atlas_composer import render_scene

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description="Teste de cena Atlas (bg + personagem)")
    parser.add_argument("--background", "-b", default="empty_city")
    parser.add_argument("--emotion", "-e", default="thoughtful")
    parser.add_argument("--camera", "-c", default="slow_zoom")
    parser.add_argument("--duration", "-d", type=float, default=8.0)
    parser.add_argument("--preview", action="store_true", help="720p rápido")
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=PROJECT_ROOT / "output" / "atlas" / "test_empty_city_thoughtful.mp4",
    )
    args = parser.parse_args()

    w, h = (1280, 720) if args.preview else (1920, 1080)
    cfg = Config()
    cfg.assets_dir = PROJECT_ROOT / "assets" / "atlas"
    if args.preview:
        cfg.apply_preview(max_duration_sec=None)

    try:
        render_scene(
            background=args.background,
            emotion=args.emotion,
            output=args.output,
            duration=args.duration,
            width=w,
            height=h,
            camera=args.camera,
            config=cfg,
        )
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1
    print("OK:", args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
