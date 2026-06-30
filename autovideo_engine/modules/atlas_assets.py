"""Assets do canal Atlas — manifest, matte e resolução de cenários."""

from __future__ import annotations

import json
from pathlib import Path

from autovideo_engine.config import Config
from autovideo_engine.modules.atlas_matte import remove_border_background

DEFAULT_ATLAS_ROOT = Path("./assets/atlas")


def atlas_root(config: Config | None = None) -> Path:
    if config is not None:
        root = config.assets_dir
        if (root / "manifest.json").exists():
            return root
    return DEFAULT_ATLAS_ROOT


def manifest_path(config: Config | None = None) -> Path:
    return atlas_root(config) / "manifest.json"


def load_manifest(config: Config | None = None) -> dict:
    path = manifest_path(config)
    if not path.exists():
        raise FileNotFoundError(f"Manifest Atlas não encontrado: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_asset(manifest: dict, kind: str, key: str, *, atlas_dir: Path) -> Path:
    aliases = manifest.get(f"{kind}_aliases", {})
    canonical = aliases.get(key, key)
    bucket = manifest.get(kind + "s")
    if bucket is None or canonical not in bucket:
        raise KeyError(f"{kind} desconhecido: {key!r} (canonical={canonical!r})")
    path = atlas_dir / bucket[canonical]
    if not path.exists():
        raise FileNotFoundError(f"Asset não encontrado: {path}")
    return path


def matte_cache_dir(config: Config) -> Path:
    dest = config.cache_dir / "atlas" / "matte"
    dest.mkdir(parents=True, exist_ok=True)
    return dest


def matte_character(char_path: Path, manifest: dict, cache_dir: Path) -> Path:
    comp = manifest.get("composition", {})
    mode = comp.get("matte_mode", "auto")
    threshold = int(comp.get("matte_threshold", 22))
    white_threshold = int(comp.get("matte_white_threshold", 35))
    dest = cache_dir / char_path.name.replace(".png", "_matte.png")
    return remove_border_background(
        char_path,
        dest,
        mode=mode,
        threshold=threshold,
        white_threshold=white_threshold,
    )


def should_flip_character(manifest: dict, emotion: str) -> bool:
    comp = manifest.get("composition", {})
    if not comp.get("flip_running_left", False):
        return False
    aliases = manifest.get("emotion_aliases", {})
    canonical = aliases.get(emotion, emotion)
    return canonical in ("running", "running_happy")
