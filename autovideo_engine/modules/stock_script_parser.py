"""
Parser de roteiros JSON — canal Stock (The Doomsday Files e similares).

Formato: input/scripts/stock/episodio.json
Schema: autovideo_engine/schemas/stock_script.schema.json
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from autovideo_engine.config import Config
from autovideo_engine.modules.script_analyzer import ScriptAnalysis, ScriptBlock

WORD_SPLIT = re.compile(r"\s+")
DURATION_TARGET = re.compile(r"^(\d+):(\d{2})$")


@dataclass
class StockSeries:
    id: str | None = None
    name: str | None = None
    season: int | None = None
    episode: int | None = None
    doomsday_file: str | None = None
    slug: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class StockIntro:
    enabled: bool = False
    intro_type: str | None = None
    doomsday_file: str | None = None
    subject: str | None = None
    status_lines: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    duration_sec: float = 5.0
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class StockScene:
    id: int
    narration: str
    pexels_keywords: list[str] = field(default_factory=list)
    duration_sec: float | None = None
    timestamp: str | None = None
    purpose: str | None = None
    retention_score: int | None = None
    emotion: str | None = None
    energy: int | None = None
    music_intensity: int | None = None
    tts_rate: str | None = None
    pause_after_ms: int = 0
    visual_priority: str | None = None
    broll_density: str | None = None
    fact_type: str | None = None
    camera: str | None = None
    hook_level: int | None = None
    transition: str | None = None
    music: str | None = None
    sfx: list[str] = field(default_factory=list)
    subtitle_breaks: list[str] = field(default_factory=list)
    image_prompt: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def narrated(self) -> bool:
        return bool(self.narration.strip())


@dataclass
class StockScript:
    title: str
    episode_id: str
    language: str
    duration_target_sec: float | None
    voice: str | None
    tts_provider: str | None
    music_style: str | None
    music_file: str | None
    music_volume: float | None
    channel: str | None
    resolution: str | None
    intro: StockIntro
    scenes: list[StockScene]
    series: StockSeries | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    source_path: Path | None = None

    def narration_text(self, *, paragraph_break: str = "\n\n") -> str:
        parts = [s.narration.strip() for s in self.scenes if s.narration.strip()]
        if not parts:
            raise ValueError("Roteiro JSON sem narração nas cenas.")
        return paragraph_break.join(parts)

    def has_pexels_keywords(self) -> bool:
        if not self.scenes:
            return False
        for scene in self.scenes:
            if not scene.pexels_keywords:
                return False
            if not scene.narrated() and scene.purpose not in ("SIMULATION_BOOT",):
                return False
        return True

    def narrated_scenes(self) -> list[StockScene]:
        return [s for s in self.scenes if s.narrated()]

    def average_music_intensity(self) -> float | None:
        values = [s.music_intensity for s in self.scenes if s.music_intensity is not None]
        if not values:
            energy = [s.energy for s in self.scenes if s.energy is not None]
            if energy:
                return sum(energy) / len(energy)
            return None
        return sum(values) / len(values)

    def to_analysis(self, config: Config) -> ScriptAnalysis:
        blocks: list[ScriptBlock] = []
        wps = config.words_per_second
        for scene in self.scenes:
            text = scene.narration.strip()
            if not text:
                if scene.purpose == "SIMULATION_BOOT" and scene.duration_sec:
                    text = " "
                else:
                    continue
            if scene.duration_sec is not None and scene.duration_sec > 0:
                est = float(scene.duration_sec)
            elif text.strip():
                est = max(1.0, len(WORD_SPLIT.split(text)) / wps)
            else:
                est = max(1.0, float(scene.duration_sec or 1.0))
            blocks.append(
                ScriptBlock(
                    id=scene.id,
                    text=text,
                    estimated_duration_sec=est,
                    keywords=list(scene.pexels_keywords),
                    purpose=scene.purpose,
                    retention_score=scene.retention_score,
                    emotion=scene.emotion,
                    energy=scene.energy,
                    music_intensity=scene.music_intensity,
                    tts_rate=scene.tts_rate,
                    pause_after_ms=scene.pause_after_ms,
                    visual_priority=scene.visual_priority,
                    broll_density=scene.broll_density,
                    fact_type=scene.fact_type,
                )
            )
        total = sum(b.estimated_duration_sec for b in blocks)
        return ScriptAnalysis(blocks=blocks, total_estimated_duration_sec=total)

    def apply_to_config(self, config: Config) -> None:
        """Aplica metadados do roteiro ao Config (voz, idioma, tags de música)."""
        lang = _normalize_lang(self.language)
        if lang:
            config.lang = lang
        if self.voice:
            voice_id = _normalize_voice_id(self.voice)
            if lang == "pt":
                config.kokoro_voice_pt = voice_id
            else:
                config.kokoro_voice_en = voice_id
        if self.tts_provider in ("kokoro", "edge"):
            config.tts_provider = self.tts_provider
        if self.music_style:
            config.background_music_tags = _music_style_to_tags(self.music_style)
        if self.music_file:
            base = config.background_music_dir
            if config.background_music_subdir:
                base = base / config.background_music_subdir
            track = base / self.music_file
            if track.exists():
                config.background_music_override = track.resolve()
            else:
                raise FileNotFoundError(f"Trilha não encontrada: {track}")
        if self.music_volume is not None:
            config.background_music_volume = self.music_volume


def is_stock_script(path: Path) -> bool:
    return path.suffix.lower() == ".json" and _looks_like_stock_json(path)


def load_stock_script(path: str | Path) -> StockScript:
    script_path = Path(path).resolve()
    data = json.loads(script_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Roteiro inválido (raiz deve ser objeto): {script_path}")

    video = data.get("video") or {}
    if not isinstance(video, dict):
        raise ValueError("Campo 'video' deve ser um objeto.")

    title = str(video.get("title") or script_path.stem).strip()
    episode_id = str(
        video.get("episode_id") or video.get("episode") or script_path.stem
    ).strip()

    scenes_raw = data.get("scenes")
    if not isinstance(scenes_raw, list) or not scenes_raw:
        raise ValueError("Roteiro stock precisa de ao menos uma cena em 'scenes'.")

    scenes: list[StockScene] = []
    for i, raw in enumerate(scenes_raw, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f"Cena {i} inválida (esperado objeto).")
        narration = str(raw.get("narration") or "").strip()
        scene_id = int(raw.get("id") or i)
        keywords = _scene_keywords(raw)
        duration = _scene_duration_sec(raw)
        retention = _optional_int(raw.get("retention_score"))
        if retention is None:
            retention = _optional_int(raw.get("hook_level"))
        scenes.append(
            StockScene(
                id=scene_id,
                narration=narration,
                pexels_keywords=keywords,
                duration_sec=duration,
                timestamp=_optional_str(raw.get("timestamp")),
                purpose=_optional_str(raw.get("purpose")),
                retention_score=retention,
                emotion=_optional_str(raw.get("emotion")),
                energy=_optional_int(raw.get("energy")),
                music_intensity=_optional_int(raw.get("music_intensity")),
                tts_rate=_optional_str(raw.get("tts_rate")),
                pause_after_ms=int(raw.get("pause_after") or raw.get("pause_after_ms") or 0),
                visual_priority=_normalize_priority(raw.get("visual_priority")),
                broll_density=_normalize_density(raw.get("broll_density")),
                fact_type=_normalize_fact_type(raw.get("fact_type")),
                camera=_optional_str(raw.get("camera")),
                hook_level=_optional_int(raw.get("hook_level")),
                transition=_optional_str(raw.get("transition")),
                music=_optional_str(raw.get("music")),
                sfx=_string_list(raw.get("sfx")),
                subtitle_breaks=_string_list(raw.get("subtitle_breaks")),
                image_prompt=_optional_str(raw.get("image_prompt")),
                raw=raw,
            )
        )

    intro_raw = data.get("intro") or {}
    intro = _parse_intro(intro_raw if isinstance(intro_raw, dict) else {})

    series_raw = data.get("series")
    series = _parse_series(series_raw) if isinstance(series_raw, dict) else None

    return StockScript(
        title=title,
        episode_id=episode_id,
        language=str(video.get("language") or "en-US"),
        duration_target_sec=_parse_duration_target(video),
        voice=_optional_str(video.get("voice")),
        tts_provider=_optional_str(video.get("tts_provider")),
        music_style=_optional_str(video.get("music_style")),
        music_file=_optional_str(video.get("music_file")),
        music_volume=float(video["music_volume"]) if video.get("music_volume") is not None else None,
        channel=_optional_str(video.get("channel")),
        resolution=_optional_str(video.get("resolution")),
        intro=intro,
        scenes=scenes,
        series=series,
        metadata=data.get("metadata") if isinstance(data.get("metadata"), dict) else {},
        source_path=script_path,
    )


def resolve_stock_analysis(
    script_path: Path,
    config: Config,
    *,
    analyzer: Any | None = None,
    max_duration_sec: float | None = None,
) -> ScriptAnalysis:
    """
    Converte roteiro JSON em ScriptAnalysis.

    Se todas as cenas tiverem pexels_keywords, pula o LLM.
    Caso contrário, analisa o texto com ScriptAnalyzer (segmentação automática).
    """
    stock = load_stock_script(script_path)
    stock.apply_to_config(config)

    if stock.has_pexels_keywords():
        analysis = stock.to_analysis(config)
    else:
        if analyzer is None:
            from autovideo_engine.modules.script_analyzer import ScriptAnalyzer

            analyzer = ScriptAnalyzer(config)
        analysis = analyzer.analyze(stock.narration_text(), max_duration_sec=max_duration_sec)

    if max_duration_sec is not None:
        analysis = analysis.trim_for_duration(max_duration_sec)
    return analysis


def resolve_narration_text(script_path: Path) -> str:
    if is_stock_script(script_path):
        return load_stock_script(script_path).narration_text()
    return script_path.read_text(encoding="utf-8")


def _looks_like_stock_json(path: Path) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return False
    if not isinstance(data, dict):
        return False
    if "scenes" in data and isinstance(data["scenes"], list):
        return True
    if "lines" in data or "characters" in data:
        return False
    return False


def _parse_intro(raw: dict[str, Any]) -> StockIntro:
    animation = raw.get("animation") if isinstance(raw.get("animation"), dict) else {}
    lines = animation.get("text") or raw.get("text") or []
    if isinstance(lines, str):
        lines = [lines]
    lines = [str(x).strip() for x in lines if str(x).strip()]
    duration = (
        animation.get("duration_sec")
        or animation.get("duration")
        or raw.get("duration_sec")
        or raw.get("duration")
        or 5
    )
    enabled = bool(raw.get("enabled", bool(lines)))
    status_lines = _string_list(raw.get("status_lines"))
    return StockIntro(
        enabled=enabled,
        intro_type=_optional_str(raw.get("type")),
        doomsday_file=_optional_str(raw.get("doomsday_file")),
        subject=_optional_str(raw.get("subject")),
        status_lines=status_lines,
        lines=lines,
        duration_sec=float(duration),
        raw=raw,
    )


def _parse_series(raw: dict[str, Any]) -> StockSeries:
    return StockSeries(
        id=_optional_str(raw.get("id")),
        name=_optional_str(raw.get("name")),
        season=_optional_int(raw.get("season")),
        episode=_optional_int(raw.get("episode")),
        doomsday_file=_optional_str(raw.get("doomsday_file")),
        slug=_optional_str(raw.get("slug")),
        raw=raw,
    )


def _scene_keywords(raw: dict[str, Any]) -> list[str]:
    keys = (
        raw.get("pexels_keywords")
        or raw.get("keywords")
        or raw.get("pixabay_keywords")
        or raw.get("pixabay_query")
        or []
    )
    if isinstance(keys, str):
        keys = [keys]
    return [str(k).strip() for k in keys if str(k).strip()]


def _scene_duration_sec(raw: dict[str, Any]) -> float | None:
    for key in ("duration_sec", "duration"):
        if key in raw and raw[key] is not None:
            return float(raw[key])
    return None


def _parse_duration_target(video: dict[str, Any]) -> float | None:
    if video.get("duration_target_minutes") is not None:
        return float(video["duration_target_minutes"]) * 60.0
    target = video.get("duration_target")
    if target is None:
        return None
    if isinstance(target, (int, float)):
        return float(target) * 60.0 if target <= 120 else float(target)
    text = str(target).strip()
    match = DURATION_TARGET.match(text)
    if match:
        return int(match.group(1)) * 60 + int(match.group(2))
    try:
        return float(text)
    except ValueError:
        return None


def _normalize_voice_id(voice: str) -> str:
    text = voice.strip()
    if " - " in text:
        text = text.rsplit(" - ", 1)[-1].strip()
    return text


def _normalize_lang(language: str) -> str:
    lang = language.strip().lower()
    if lang.startswith("pt"):
        return "pt"
    if lang.startswith("en"):
        return "en"
    return lang[:2] if len(lang) >= 2 else "en"


def _music_style_to_tags(style: str) -> list[str]:
    slug = re.sub(r"[^\w\s+]+", "", style.lower()).strip()
    slug = re.sub(r"\s+", "+", slug)
    return [slug] if slug else []


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    return int(value)


def _string_list(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    return [str(x).strip() for x in value if str(x).strip()]


def parse_tts_rate(rate: str | None, *, default: float = 1.0) -> float:
    """Converte '-5%' / '+10%' ou multiplicador Kokoro (0.85–1.15)."""
    if not rate:
        return default
    text = str(rate).strip()
    if text.endswith("%"):
        return max(0.5, min(1.5, 1.0 + float(text[:-1]) / 100.0))
    try:
        value = float(text)
        if value > 3.0:
            return max(0.5, min(1.5, 1.0 + value / 100.0))
        return max(0.5, min(1.5, value))
    except ValueError:
        return default


def scaled_music_volume(base_volume: float, stock: StockScript) -> float:
    """Ajusta volume da trilha com base em music_intensity / energy médio."""
    avg = stock.average_music_intensity()
    if avg is None:
        return base_volume
    # intensity 1–10 → 60%–100% do volume base
    scale = 0.6 + (avg / 10.0) * 0.4
    return round(base_volume * scale, 3)


def _normalize_priority(value: Any) -> str | None:
    text = _optional_str(value)
    if not text:
        return None
    return text.upper()


def _normalize_density(value: Any) -> str | None:
    text = _optional_str(value)
    if not text:
        return None
    return text.lower()


def _normalize_fact_type(value: Any) -> str | None:
    text = _optional_str(value)
    if not text:
        return None
    return text.lower()
