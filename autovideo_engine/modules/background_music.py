"""
Trilha sonora de fundo — pasta local ou busca automática (Jamendo, royalty-free).

Prioridade:
  1. Arquivo aleatório em ./background_music/
  2. Se pasta vazia + JAMENDO_CLIENT_ID → busca, baixa e salva na pasta
  3. Sem trilha → pipeline segue só com narração
"""

from __future__ import annotations

import logging
import random
import re
from pathlib import Path

import requests

from autovideo_engine.config import Config

logger = logging.getLogger(__name__)

JAMENDO_TRACKS_URL = "https://api.jamendo.com/v3.0/tracks/"
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}

SEARCH_TAGS_STOCK = (
    "cinematic+ambient",
    "documentary+suspense",
    "dark+atmospheric",
    "epic+dramatic",
    "space+ambient",
)

SEARCH_TAGS_ETERNAL = (
    "ambient+peaceful",
    "cinematic+emotional",
    "orchestral+calm",
    "piano+ambient",
    "spiritual+ambient",
    "acoustic+gentle",
)


class BackgroundMusicError(Exception):
    """Falha ao resolver trilha de fundo."""


class BackgroundMusicResolver:
    """Escolhe ou baixa uma trilha documentário/suspense."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.config.background_music_dir.mkdir(parents=True, exist_ok=True)

    def resolve(self) -> Path | None:
        """Retorna caminho de uma trilha ou None se desabilitado/indisponível."""
        if not self.config.background_music_enabled:
            return None

        override = self.config.background_music_override
        if override and override.exists():
            logger.info("Trilha do roteiro: %s", override.name)
            return override

        local = self._pick_local()
        if local:
            logger.info("Trilha local: %s", local.relative_to(self.config.background_music_dir))
            return local

        if not self.config.auto_fetch_background_music:
            logger.info(
                "Pasta %s vazia — trilha desligada (adicione MP3s ou ative auto-fetch).",
                self.config.background_music_dir,
            )
            return None

        if not self.config.jamendo_client_id:
            logger.warning(
                "Sem trilhas em %s. Adicione MP3s ou configure JAMENDO_CLIENT_ID "
                "(grátis em https://developer.jamendo.com/) para busca automática.",
                self.config.background_music_dir,
            )
            return None

        try:
            downloaded = self._fetch_from_jamendo()
            logger.info("Trilha baixada automaticamente: %s", downloaded.name)
            return downloaded
        except BackgroundMusicError as exc:
            logger.warning("Busca automática de trilha falhou: %s", exc)
            return None

    def _music_search_dirs(self) -> list[Path]:
        """Pastas em ordem de prioridade: subpasta do canal → raiz."""
        base = self.config.background_music_dir
        base.mkdir(parents=True, exist_ok=True)
        dirs: list[Path] = []
        if self.config.background_music_subdir:
            sub = base / self.config.background_music_subdir
            sub.mkdir(parents=True, exist_ok=True)
            dirs.append(sub)
        if base not in dirs:
            dirs.append(base)
        return dirs

    def _jamendo_tags(self) -> tuple[str, ...]:
        if self.config.background_music_tags:
            return tuple(self.config.background_music_tags)
        if self.config.channel_id == "eternal":
            return SEARCH_TAGS_ETERNAL
        return SEARCH_TAGS_STOCK

    def _pick_local(self) -> Path | None:
        for folder in self._music_search_dirs():
            tracks = sorted(
                p
                for p in folder.iterdir()
                if p.is_file()
                and p.suffix.lower() in AUDIO_EXTENSIONS
                and not p.name.startswith(".")
            )
            if tracks:
                if folder != self.config.background_music_dir:
                    logger.info("Trilha do canal em %s/", folder.name)
                return random.choice(tracks)
        return None

    def _fetch_from_jamendo(self) -> Path:
        tags = random.choice(self._jamendo_tags())
        dest_dir = (
            self.config.background_music_dir / self.config.background_music_subdir
            if self.config.background_music_subdir
            else self.config.background_music_dir
        )
        dest_dir.mkdir(parents=True, exist_ok=True)
        params = {
            "client_id": self.config.jamendo_client_id,
            "format": "json",
            "limit": 20,
            "tags": tags,
            "order": "popularity_total",
            "audioformat": "mp32",
            "include": "musicinfo",
        }
        response = requests.get(JAMENDO_TRACKS_URL, params=params, timeout=30)
        response.raise_for_status()
        data = response.json()
        tracks = data.get("results") or []
        if not tracks:
            raise BackgroundMusicError(f"Jamendo sem resultados para tags '{tags}'")

        random.shuffle(tracks)
        for track in tracks:
            audio_url = track.get("audio") or track.get("audiodownload")
            if not audio_url:
                continue
            title = track.get("name") or "track"
            track_id = track.get("id") or random.randint(1000, 9999)
            safe = re.sub(r"[^\w\-]+", "_", title.lower()).strip("_")[:40] or "track"
            dest = dest_dir / f"jamendo_{track_id}_{safe}.mp3"
            if dest.exists() and dest.stat().st_size > 10_000:
                return dest
            try:
                self._download(audio_url, dest)
                artist = (track.get("artist_name") or "Jamendo").strip()
                logger.info(
                    "Jamendo: '%s' — %s (tags: %s, licença CC)",
                    title,
                    artist,
                    tags.replace("+", ", "),
                )
                return dest
            except requests.RequestException:
                continue

        raise BackgroundMusicError("Não foi possível baixar nenhuma faixa do Jamendo.")

    @staticmethod
    def _download(url: str, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with requests.get(url, stream=True, timeout=120) as response:
            response.raise_for_status()
            with dest.open("wb") as handle:
                for chunk in response.iter_content(chunk_size=65536):
                    if chunk:
                        handle.write(chunk)
        if dest.stat().st_size < 10_000:
            dest.unlink(missing_ok=True)
            raise BackgroundMusicError("Download de trilha incompleto.")
