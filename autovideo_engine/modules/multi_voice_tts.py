"""TTS multi-voz (Edge) para diálogos — uma faixa por personagem."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from autovideo_engine.modules.audio_utils import concat_audio_ffmpeg, probe_duration
from autovideo_engine.modules.dialogue_parser import DialogueEpisode, TimedDialogueLine
from autovideo_engine.modules.tts_edge import prepare_script_for_tts

logger = logging.getLogger(__name__)


async def _synthesize_line(
    text: str,
    voice: str,
    output: Path,
    *,
    rate: str,
    pitch: str,
    volume: str,
) -> None:
    import edge_tts

    output.parent.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(
        prepare_script_for_tts(text),
        voice,
        rate=rate,
        pitch=pitch,
        volume=volume,
    )
    await communicate.save(str(output))


def generate_dialogue_audio(
    episode: DialogueEpisode,
    cache_dir: Path,
    *,
    rate: str = "+0%",
    pitch: str = "+0Hz",
    volume: str = "+0%",
    pause_sec: float = 0.4,
    skip_if_cached: bool = False,
) -> tuple[Path, list[TimedDialogueLine]]:
    """
    Gera MP3 por fala, concatena na ordem e devolve timeline com timestamps.
    """
    work_dir = cache_dir / "dialogue" / episode.episode_id / episode.lang
    merged = work_dir / "dialogue_full.mp3"
    if skip_if_cached and merged.exists() and merged.stat().st_size > 1024:
        timing_path = work_dir / "timing.json"
        if timing_path.exists():
            import json

            raw = json.loads(timing_path.read_text(encoding="utf-8"))
            timed = [
                TimedDialogueLine(
                    index=r["index"],
                    speaker=r["speaker"],
                    text=r["text"],
                    start=r["start"],
                    end=r["end"],
                )
                for r in raw
            ]
            logger.info("Diálogo em cache: %s (%d falas)", merged, len(timed))
            return merged, timed

    line_files: list[Path] = []
    timed_lines: list[TimedDialogueLine] = []
    t = 0.0

    async def _run_all() -> None:
        for line in episode.lines:
            char = episode.characters[line.speaker]
            voice = char.voice_for_lang(episode.lang)
            line_rate, line_pitch, line_volume = char.tts_params_for_lang(
                episode.lang,
                default_rate=rate,
                default_pitch=pitch,
                default_volume=volume,
            )
            out = work_dir / "lines" / f"{line.index:03d}_{line.speaker}.mp3"
            logger.info(
                "  [%03d] %s (%s | rate=%s pitch=%s)...",
                line.index,
                line.speaker,
                voice,
                line_rate,
                line_pitch,
            )
            await _synthesize_line(
                line.text,
                voice,
                out,
                rate=line_rate,
                pitch=line_pitch,
                volume=line_volume,
            )

    try:
        asyncio.run(_run_all())
    except ImportError as exc:
        raise RuntimeError("Instale edge-tts: pip install edge-tts") from exc

    for line in episode.lines:
        out = work_dir / "lines" / f"{line.index:03d}_{line.speaker}.mp3"
        if not out.exists():
            raise RuntimeError(f"Áudio da linha {line.index} não gerado: {out}")
        dur = probe_duration(out)
        timed_lines.append(
            TimedDialogueLine(
                index=line.index,
                speaker=line.speaker,
                text=line.text,
                start=t,
                end=t + dur,
                audio_path=out,
            )
        )
        line_files.append(out)
        t += dur
        if pause_sec > 0 and line.index < len(episode.lines):
            t += pause_sec

    concat_audio_ffmpeg(line_files, merged, pause_sec=pause_sec)

    import json

    (work_dir / "timing.json").write_text(
        json.dumps(
            [
                {
                    "index": ln.index,
                    "speaker": ln.speaker,
                    "text": ln.text,
                    "start": ln.start,
                    "end": ln.end,
                }
                for ln in timed_lines
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    total = probe_duration(merged)
    logger.info(
        "Diálogo completo: %s | %d falas | %.1fs",
        merged.name,
        len(timed_lines),
        total,
    )
    return merged, timed_lines
