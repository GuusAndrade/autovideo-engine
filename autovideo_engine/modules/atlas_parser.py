"""Parser de roteiros Atlas — episódios com cenas visuais."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class NarratorProfile:
    name: str
    voice_pt: str
    voice_en: str
    tts_provider: str = "edge"
    gemini_voice_pt: str = "Achird"
    gemini_voice_en: str = "Charon"
    gemini_model: str = "gemini-2.5-flash-preview-tts"
    gemini_style_pt: str | None = None
    gemini_style_en: str | None = None
    kokoro_voice_pt: str = "pm_alex"
    kokoro_voice_en: str = "am_michael"
    rate_pt: str | None = None
    rate_en: str | None = None
    pitch_pt: str | None = None
    pitch_en: str | None = None
    volume_pt: str | None = None
    volume_en: str | None = None

    def voice_for_lang(self, lang: str) -> str:
        if lang == "pt":
            return self.voice_pt
        if lang == "en":
            return self.voice_en
        raise ValueError(f"Idioma não suportado: {lang}")

    def gemini_voice_for_lang(self, lang: str) -> str:
        if lang == "pt":
            return self.gemini_voice_pt
        if lang == "en":
            return self.gemini_voice_en
        raise ValueError(f"Idioma não suportado: {lang}")

    def gemini_style_for_lang(self, lang: str) -> str | None:
        if lang == "pt":
            return self.gemini_style_pt
        if lang == "en":
            return self.gemini_style_en
        return None

    def kokoro_voice_for_lang(self, lang: str) -> str:
        if lang == "pt":
            return self.kokoro_voice_pt
        if lang == "en":
            return self.kokoro_voice_en
        raise ValueError(f"Idioma não suportado: {lang}")

    def tts_params_for_lang(
        self,
        lang: str,
        *,
        default_rate: str,
        default_pitch: str,
        default_volume: str,
    ) -> tuple[str, str, str]:
        if lang == "pt":
            return (
                self.rate_pt or default_rate,
                self.pitch_pt or default_pitch,
                self.volume_pt or default_volume,
            )
        if lang == "en":
            return (
                self.rate_en or default_rate,
                self.pitch_en or default_pitch,
                self.volume_en or default_volume,
            )
        raise ValueError(f"Idioma não suportado: {lang}")


@dataclass
class AtlasScene:
    index: int
    text: str
    background: str
    emotion: str
    camera: str
    chapter: str | None = None


@dataclass
class TimedAtlasScene(AtlasScene):
    start: float = 0.0
    end: float = 0.0
    audio_path: Path | None = None


@dataclass
class AtlasEpisode:
    episode_id: str
    title: str
    lang: str
    narrator: NarratorProfile
    scenes: list[AtlasScene]


def _text_for_lang(scene: dict, lang: str) -> str:
    if lang == "pt":
        text = scene.get("text_pt") or scene.get("text")
    elif lang == "en":
        text = scene.get("text_en") or scene.get("text")
    else:
        text = scene.get("text")
    if not text or not str(text).strip():
        raise ValueError(f"Cena {scene.get('index', '?')} sem texto para idioma {lang}")
    return str(text).strip()


def load_atlas_episode(script_path: Path, *, lang: str) -> AtlasEpisode:
    raw = json.loads(script_path.read_text(encoding="utf-8"))
    episode_id = raw.get("episode") or script_path.stem.replace(f".{lang}", "")
    title_key = f"title_{lang}" if lang != "pt" else "title"
    title = raw.get(title_key) or raw.get("title") or episode_id

    narrator_raw = raw.get("narrator") or {}
    narrator = NarratorProfile(
        name=narrator_raw.get("name", "Atlas"),
        voice_pt=narrator_raw.get("voice_pt", "pt-BR-AntonioNeural"),
        voice_en=narrator_raw.get("voice_en", "en-US-ChristopherNeural"),
        tts_provider=narrator_raw.get("tts_provider", raw.get("tts_provider", "edge")),
        gemini_voice_pt=narrator_raw.get("gemini_voice_pt", "Achird"),
        gemini_voice_en=narrator_raw.get("gemini_voice_en", "Charon"),
        gemini_model=narrator_raw.get("gemini_model", "gemini-2.5-flash-preview-tts"),
        gemini_style_pt=narrator_raw.get("gemini_style_pt"),
        gemini_style_en=narrator_raw.get("gemini_style_en"),
        kokoro_voice_pt=narrator_raw.get("kokoro_voice_pt", "pm_alex"),
        kokoro_voice_en=narrator_raw.get("kokoro_voice_en", "am_michael"),
        rate_pt=narrator_raw.get("rate_pt"),
        rate_en=narrator_raw.get("rate_en"),
        pitch_pt=narrator_raw.get("pitch_pt"),
        pitch_en=narrator_raw.get("pitch_en"),
        volume_pt=narrator_raw.get("volume_pt"),
        volume_en=narrator_raw.get("volume_en"),
    )

    defaults = raw.get("defaults", {})
    def_bg = defaults.get("background", "apartment")
    def_emotion = defaults.get("emotion", "neutral")
    def_camera = defaults.get("camera", "slow_zoom")

    scenes: list[AtlasScene] = []
    for i, scene in enumerate(raw.get("scenes", []), start=1):
        scenes.append(
            AtlasScene(
                index=int(scene.get("index", i)),
                text=_text_for_lang(scene, lang),
                background=scene.get("background", def_bg),
                emotion=scene.get("emotion", def_emotion),
                camera=scene.get("camera", def_camera),
                chapter=scene.get("chapter"),
            )
        )

    if not scenes:
        raise ValueError(f"Roteiro sem cenas: {script_path}")

    return AtlasEpisode(
        episode_id=episode_id,
        title=title,
        lang=lang,
        narrator=narrator,
        scenes=scenes,
    )
