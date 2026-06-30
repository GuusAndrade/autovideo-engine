"""
Etapa 3 — Legendas automáticas com timestamps via faster-whisper.

Gera segmentos palavra-a-palavra (ou frases curtas) com início e fim precisos.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterator

from faster_whisper import WhisperModel

from autovideo_engine.config import Config

logger = logging.getLogger(__name__)


@dataclass
class SubtitleCue:
    """Um trecho de legenda com timestamps."""

    start: float
    end: float
    text: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SubtitleTrack:
    """Faixa completa de legendas."""

    cues: list[SubtitleCue]
    language: str | None = None

    def to_dict(self) -> dict:
        return {
            "language": self.language,
            "cues": [c.to_dict() for c in self.cues],
        }

    @classmethod
    def from_dict(cls, data: dict) -> SubtitleTrack:
        cues = [SubtitleCue(**c) for c in data.get("cues", [])]
        return cls(cues=cues, language=data.get("language"))


class SubtitleGenerator:
    """Transcreve áudio com Whisper e produz cues com timestamps."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self._model: WhisperModel | None = None

    @property
    def model(self) -> WhisperModel:
        if self._model is None:
            logger.info(
                "Carregando modelo Whisper '%s' (%s)...",
                self.config.whisper_model,
                self.config.whisper_device,
            )
            self._model = WhisperModel(
                self.config.whisper_model,
                device=self.config.whisper_device,
                compute_type=self.config.whisper_compute_type,
            )
        return self._model

    def transcribe(
        self, audio_path: str | Path, max_duration_sec: float | None = None
    ) -> SubtitleTrack:
        """Transcreve o áudio e retorna cues agrupados em frases curtas."""
        audio_path = Path(audio_path)
        if not audio_path.exists():
            raise FileNotFoundError(f"Arquivo de áudio não encontrado: {audio_path}")

        transcribe_kwargs: dict = {
            "word_timestamps": True,
            "vad_filter": True,
        }
        if max_duration_sec is not None:
            transcribe_kwargs["clip_timestamps"] = f"0,{max_duration_sec}"
            logger.info(
                "Transcrevendo %s (primeiros %.0fs)...",
                audio_path.name,
                max_duration_sec,
            )
        else:
            logger.info("Transcrevendo %s...", audio_path.name)

        segments, info = self.model.transcribe(str(audio_path), **transcribe_kwargs)

        cues = list(self._build_cues(segments))
        logger.info("Transcrição concluída: %d cues, idioma=%s", len(cues), info.language)

        return SubtitleTrack(cues=cues, language=info.language)

    def _build_cues(self, segments: Iterator) -> Iterator[SubtitleCue]:
        """
        Agrupa palavras em frases curtas (máx. ~6 palavras ou pausa > 0.4s)
        para legendas legíveis estilo documentário.
        """
        buffer_words: list[str] = []
        buffer_start: float | None = None
        buffer_end: float = 0.0
        max_words = 6
        pause_threshold = 0.4

        for segment in segments:
            if not segment.words:
                text = (segment.text or "").strip()
                if text:
                    yield SubtitleCue(start=segment.start, end=segment.end, text=text)
                continue

            prev_end: float | None = None
            for word in segment.words:
                wtext = (word.word or "").strip()
                if not wtext:
                    continue

                if buffer_start is None:
                    buffer_start = word.start

                if prev_end is not None and (word.start - prev_end) > pause_threshold:
                    if buffer_words:
                        yield SubtitleCue(
                            start=buffer_start,
                            end=buffer_end,
                            text=" ".join(buffer_words),
                        )
                    buffer_words = []
                    buffer_start = word.start

                buffer_words.append(wtext)
                buffer_end = word.end
                prev_end = word.end

                if len(buffer_words) >= max_words:
                    yield SubtitleCue(
                        start=buffer_start,
                        end=buffer_end,
                        text=" ".join(buffer_words),
                    )
                    buffer_words = []
                    buffer_start = None

        if buffer_words and buffer_start is not None:
            yield SubtitleCue(
                start=buffer_start,
                end=buffer_end,
                text=" ".join(buffer_words),
            )

    def export_srt(self, track: SubtitleTrack, path: str | Path) -> Path:
        """Exporta legendas no formato SRT."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)

        lines: list[str] = []
        for i, cue in enumerate(track.cues, start=1):
            lines.append(str(i))
            lines.append(f"{_format_srt_time(cue.start)} --> {_format_srt_time(cue.end)}")
            lines.append(cue.text)
            lines.append("")

        path.write_text("\n".join(lines), encoding="utf-8")
        logger.info("SRT exportado: %s", path)
        return path


def save_subtitles(track: SubtitleTrack, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(track.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")


def load_subtitles(path: str | Path) -> SubtitleTrack:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return SubtitleTrack.from_dict(data)


def _format_srt_time(seconds: float) -> str:
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds % 1) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"
