"""Pipeline Atlas — narração + cenas animadas + legendas."""

from __future__ import annotations

import logging
from pathlib import Path

from autovideo_engine.config import Config
from autovideo_engine.modules.atlas_composer import AtlasComposer
from autovideo_engine.modules.atlas_parser import AtlasEpisode, TimedAtlasScene, load_atlas_episode
from autovideo_engine.modules.atlas_tts import build_timed_scenes_from_external_audio, generate_atlas_audio
from autovideo_engine.modules.audio_utils import mix_narration_with_background, probe_duration
from autovideo_engine.modules.background_music import BackgroundMusicResolver
from autovideo_engine.modules.dialogue_parser import TimedDialogueLine
from autovideo_engine.modules.dialogue_subtitles import subtitles_from_dialogue
from autovideo_engine.modules.subtitle_generator import SubtitleGenerator, save_subtitles

logger = logging.getLogger(__name__)


def _timed_scenes_as_dialogue(timed_scenes) -> list[TimedDialogueLine]:
    return [
        TimedDialogueLine(
            index=s.index,
            speaker="Atlas",
            text=s.text,
            start=s.start,
            end=s.end,
            audio_path=s.audio_path,
        )
        for s in timed_scenes
    ]


def run_atlas_pipeline(
    config: Config,
    script_path: Path,
    output_path: Path,
    *,
    lang: str,
    skip_tts: bool = False,
    skip_subtitles: bool = False,
    no_music: bool = False,
    external_audio: Path | None = None,
) -> Path:
    episode = load_atlas_episode(script_path, lang=lang)

    logger.info(
        "Episódio Atlas: %s | %s | %d cenas | idioma=%s",
        episode.episode_id,
        episode.title,
        len(episode.scenes),
        lang,
    )

    if external_audio is not None:
        if not external_audio.exists():
            raise FileNotFoundError(f"Narração não encontrada: {external_audio}")
        logger.info("Narração externa: %s (%.1fs)", external_audio.name, probe_duration(external_audio))
        narration_path, timed_scenes = build_timed_scenes_from_external_audio(
            episode, external_audio
        )
    else:
        narration_path, timed_scenes = generate_atlas_audio(
            episode,
            config.cache_dir,
            rate=config.edge_rate,
            pitch=config.edge_pitch,
            volume=config.edge_volume,
            pause_sec=config.dialogue_pause_sec,
            skip_if_cached=skip_tts,
            tts_provider=config.tts_provider or episode.narrator.tts_provider,
            gemini_api_key=config.gemini_api_key,
        )

    audio_path = narration_path
    if config.background_music_enabled and not no_music:
        bg = BackgroundMusicResolver(config).resolve()
        if bg:
            mixed = (
                config.cache_dir
                / "atlas"
                / episode.episode_id
                / f"{lang}_with_music.m4a"
            )
            try:
                audio_path = mix_narration_with_background(
                    narration_path,
                    bg,
                    mixed,
                    background_volume=config.background_music_volume,
                    duration_sec=probe_duration(narration_path),
                )
            except Exception as exc:
                logger.warning("Trilha falhou, usando só narração: %s", exc)

    subs_cache = (
        config.cache_dir / "atlas" / episode.episode_id / f"subtitles_{lang}.json"
    )
    dialogue_lines = _timed_scenes_as_dialogue(timed_scenes)

    if skip_subtitles and subs_cache.exists():
        from autovideo_engine.modules.subtitle_generator import load_subtitles

        subtitles = load_subtitles(subs_cache)
    elif external_audio is not None:
        logger.info("Legendas: Whisper (narração gravada)...")
        subtitle_gen = SubtitleGenerator(config)
        subtitles = subtitle_gen.transcribe(narration_path)
        save_subtitles(subtitles, subs_cache)
        subtitle_gen.export_srt(subtitles, subs_cache.with_suffix(".srt"))
    else:
        subtitles = subtitles_from_dialogue(dialogue_lines, lang)
        save_subtitles(subtitles, subs_cache)
        SubtitleGenerator(config).export_srt(
            subtitles, subs_cache.with_suffix(".srt")
        )

    src = "Whisper" if external_audio is not None else "roteiro"
    logger.info("  %d legendas (%s)", len(subtitles.cues), src)

    output_path.parent.mkdir(parents=True, exist_ok=True)

    composer = AtlasComposer(config)
    composer.compose(
        timed_scenes=timed_scenes,
        audio_path=audio_path,
        subtitles=subtitles,
        output_path=output_path,
        episode_id=episode.episode_id,
    )
    return output_path
