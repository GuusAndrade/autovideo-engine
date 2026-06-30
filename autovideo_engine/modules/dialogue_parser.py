"""
Parser de roteiros em diálogo (JSON) — canal Encontros Eternos.

Formato: input/scripts/eternal/episodio.pt.json
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class CharacterProfile:
    name: str
    voice_pt: str
    voice_en: str
    assets_dir: str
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
class DialogueLine:
    index: int
    speaker: str
    text: str


@dataclass
class TimedDialogueLine(DialogueLine):
    start: float = 0.0
    end: float = 0.0
    audio_path: Path | None = None


@dataclass
class DialogueEpisode:
    episode_id: str
    title: str
    lang: str
    characters: dict[str, CharacterProfile]
    lines: list[DialogueLine]
    assets_root: Path | None = None

    def character_assets(self, speaker: str) -> Path:
        if not self.assets_root:
            raise ValueError("assets_root não definido no episódio.")
        char = self.characters.get(speaker)
        if not char:
            raise KeyError(f"Personagem desconhecido: {speaker}")
        return self.assets_root / char.assets_dir


def load_dialogue_episode(
    path: Path,
    lang: str,
    assets_root: Path | None = None,
) -> DialogueEpisode:
    data = json.loads(path.read_text(encoding="utf-8"))
    episode_id = data.get("episode") or path.stem
    title_key = f"title_{lang}"
    title = data.get(title_key) or data.get("title") or episode_id

    characters: dict[str, CharacterProfile] = {}
    for name, cfg in data.get("characters", {}).items():
        characters[name] = CharacterProfile(
            name=name,
            voice_pt=cfg["voice_pt"],
            voice_en=cfg["voice_en"],
            assets_dir=cfg["assets_dir"],
            rate_pt=cfg.get("rate_pt"),
            rate_en=cfg.get("rate_en"),
            pitch_pt=cfg.get("pitch_pt"),
            pitch_en=cfg.get("pitch_en"),
            volume_pt=cfg.get("volume_pt"),
            volume_en=cfg.get("volume_en"),
        )

    lines: list[DialogueLine] = []
    for i, row in enumerate(data.get("lines", []), start=1):
        text_key = f"text_{lang}"
        text = row.get(text_key) or row.get("text")
        if not text or not str(text).strip():
            raise ValueError(f"Linha {i} sem texto para idioma '{lang}'.")
        speaker = row["speaker"]
        if speaker not in characters:
            raise ValueError(f"Linha {i}: speaker '{speaker}' não está em characters.")
        lines.append(DialogueLine(index=i, speaker=speaker, text=str(text).strip()))

    if not lines:
        raise ValueError("Roteiro de diálogo sem linhas.")

    root = assets_root
    if root is None and data.get("assets_root"):
        root = Path(data["assets_root"])

    return DialogueEpisode(
        episode_id=episode_id,
        title=title,
        lang=lang,
        characters=characters,
        lines=lines,
        assets_root=root,
    )


def save_dialogue_cache(episode: DialogueEpisode, path: Path) -> None:
    payload = {
        "episode_id": episode.episode_id,
        "title": episode.title,
        "lang": episode.lang,
        "lines": [
            {"index": ln.index, "speaker": ln.speaker, "text": ln.text}
            for ln in episode.lines
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
