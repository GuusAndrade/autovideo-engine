"""Utilitários de áudio — junta múltiplos arquivos e mixa trilha de fundo."""

from __future__ import annotations

import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import imageio_ffmpeg
from moviepy.editor import AudioFileClip, concatenate_audioclips
from moviepy.audio.AudioClip import AudioArrayClip

logger = logging.getLogger(__name__)


def get_ffmpeg() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


def probe_duration(path: Path) -> float:
    """Retorna duração do áudio/vídeo em segundos."""
    ffmpeg = get_ffmpeg()
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path)],
        capture_output=True,
        text=True,
    )
    for line in result.stderr.splitlines():
        if "Duration:" in line:
            match = re.search(
                r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)",
                line,
            )
            if match:
                h, m, s = match.groups()
                return int(h) * 3600 + int(m) * 60 + float(s)
    raise RuntimeError(f"Não foi possível ler duração de {path}")


def resolve_audio_path(audio_paths: list[Path], cache_dir: Path) -> Path:
    """
    Retorna o áudio único a processar.

    Se houver mais de um arquivo, concatena na ordem informada e salva em cache.
    """
    if len(audio_paths) == 1:
        return audio_paths[0]

    merged_path = cache_dir / "merged_audio.mp3"
    logger.info(
        "Juntando %d áudios em sequência → %s",
        len(audio_paths),
        merged_path.name,
    )
    return merge_audio_files(audio_paths, merged_path)


def merge_audio_files(paths: list[Path], output: Path) -> Path:
    """Concatena áudios MP3/WAV na ordem da lista."""
    return concat_audio_files(paths, output, pause_sec=0.0)


def concat_audio_files(
    paths: list[Path],
    output: Path,
    *,
    pause_sec: float = 0.0,
) -> Path:
    """Concatena áudios; pause_sec insere silêncio entre cada faixa."""
    output.parent.mkdir(parents=True, exist_ok=True)
    clips: list[AudioFileClip] = []

    try:
        for i, path in enumerate(paths):
            if not path.exists():
                raise FileNotFoundError(f"Áudio não encontrado: {path}")
            clips.append(AudioFileClip(str(path)))
            if pause_sec > 0 and i < len(paths) - 1:
                clips.append(_silent_audio(pause_sec))

        merged = concatenate_audioclips(clips)
        merged.write_audiofile(str(output), logger=None)
        duration = merged.duration
        merged.close()
        logger.info("Áudio concatenado: %s (%.1fs)", output.name, duration)
        return output
    finally:
        for clip in clips:
            clip.close()


def concat_audio_ffmpeg(paths: list[Path], output: Path, pause_sec: float = 0.0) -> Path:
    """Alias — concatena via MoviePy (áudio leve, poucas faixas)."""
    return concat_audio_files(paths, output, pause_sec=pause_sec)


@dataclass
class TimedAudioSegment:
    """Faixa de áudio + silêncio opcional após ela."""

    path: Path
    pause_after_sec: float = 0.0


def concat_timed_segments(segments: list[TimedAudioSegment], output: Path) -> Path:
    """Concatena faixas com pausas variáveis entre cenas (pause_after do JSON)."""
    if not segments:
        raise ValueError("Nenhum segmento de áudio para concatenar.")
    output.parent.mkdir(parents=True, exist_ok=True)
    clips: list[AudioFileClip] = []

    try:
        for i, segment in enumerate(segments):
            if not segment.path.exists():
                raise FileNotFoundError(f"Áudio não encontrado: {segment.path}")
            clips.append(AudioFileClip(str(segment.path)))
            if segment.pause_after_sec > 0 and i < len(segments) - 1:
                clips.append(_silent_audio(segment.pause_after_sec))

        merged = concatenate_audioclips(clips)
        merged.write_audiofile(str(output), logger=None)
        duration = merged.duration
        merged.close()
        logger.info(
            "Áudio com pausas: %s (%d cenas, %.1fs)",
            output.name,
            len(segments),
            duration,
        )
        return output
    finally:
        for clip in clips:
            clip.close()


def _silent_audio(duration: float) -> AudioArrayClip:
    """Clip de silêncio entre falas de diálogo."""
    import numpy as np

    fps = 44100
    n_samples = max(1, int(duration * fps))
    return AudioArrayClip(np.zeros((n_samples, 1)), fps=fps)


def mix_narration_with_background(
    narration_path: Path,
    background_path: Path,
    output_path: Path,
    *,
    background_volume: float = 0.15,
    duration_sec: float | None = None,
) -> Path:
    """
    Mixa narração (100%) + trilha de fundo (volume reduzido, em loop).

    Usa FFmpeg direto — baixo uso de RAM.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    duration = duration_sec if duration_sec is not None else probe_duration(narration_path)
    ffmpeg = get_ffmpeg()

    # Trilha em loop, volume baixo; amix corta na duração da narração
    filter_complex = (
        f"[1:a]volume={background_volume}[bg];"
        f"[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2[aout]"
    )
    cmd = [
        ffmpeg, "-y",
        "-i", str(narration_path),
        "-stream_loop", "-1",
        "-i", str(background_path),
        "-t", f"{duration:.3f}",
        "-filter_complex", filter_complex,
        "-map", "[aout]",
        "-c:a", "aac",
        "-b:a", "192k",
        str(output_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"Mixagem de trilha falhou:\n{result.stderr[-600:]}"
        )

    logger.info(
        "Trilha mixada (%.0f%%) → %s (%.1fs)",
        background_volume * 100,
        output_path.name,
        duration,
    )
    return output_path
