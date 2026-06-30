"""Pipeline Encontros Eternos — diálogo multi-voz + imagens locais."""

from __future__ import annotations

import logging
from pathlib import Path

from autovideo_engine.config import Config
from autovideo_engine.modules.audio_utils import mix_narration_with_background, probe_duration
from autovideo_engine.modules.background_music import BackgroundMusicResolver
from autovideo_engine.modules.dialogue_composer import DialogueComposer
from autovideo_engine.modules.dialogue_parser import load_dialogue_episode
from autovideo_engine.modules.dialogue_subtitles import subtitles_from_dialogue
from autovideo_engine.modules.hyperframes_composer import HyperFramesDialogueComposer
from autovideo_engine.modules.multi_voice_tts import generate_dialogue_audio
from autovideo_engine.modules.subtitle_generator import SubtitleGenerator, save_subtitles

logger = logging.getLogger(__name__)


def run_eternal_pipeline(
    config: Config,
    script_path: Path,
    output_path: Path,
    *,
    lang: str,
    assets_dir: Path,
    skip_tts: bool = False,
    skip_subtitles: bool = False,
    no_music: bool = False,
) -> Path:
    if not assets_dir.exists():
        raise FileNotFoundError(
            f"Pasta de assets não encontrada: {assets_dir}\n"
            "Crie subpastas por personagem (ex: davi/, paulo/) com imagens .jpg"
        )

    episode = load_dialogue_episode(script_path, lang=lang, assets_root=assets_dir)

    for name, char in episode.characters.items():
        folder = assets_dir / char.assets_dir
        if not folder.is_dir():
            folder.mkdir(parents=True, exist_ok=True)
            logger.warning(
                "Pasta do personagem '%s' criada vazia: %s — "
                "HyperFrames usará placeholder até você adicionar imagens.",
                name,
                folder,
            )

    logger.info(
        "Episódio: %s | %s | %d falas | idioma=%s",
        episode.episode_id,
        episode.title,
        len(episode.lines),
        lang,
    )

    narration_path, timed_lines = generate_dialogue_audio(
        episode,
        config.cache_dir,
        rate=config.edge_rate,
        pitch=config.edge_pitch,
        volume=config.edge_volume,
        pause_sec=config.dialogue_pause_sec,
        skip_if_cached=skip_tts,
    )

    audio_path = narration_path
    if config.background_music_enabled and not no_music:
        bg = BackgroundMusicResolver(config).resolve()
        if bg:
            mixed = config.cache_dir / "dialogue" / episode.episode_id / f"{lang}_with_music.m4a"
            try:
                audio_path = mix_narration_with_background(
                    narration_path,
                    bg,
                    mixed,
                    background_volume=config.background_music_volume,
                    duration_sec=probe_duration(narration_path),
                )
            except Exception as exc:
                logger.warning("Trilha falhou, usando só diálogo: %s", exc)

    subs_cache = config.cache_dir / "dialogue" / episode.episode_id / f"subtitles_{lang}.json"
    if skip_subtitles and subs_cache.exists():
        from autovideo_engine.modules.subtitle_generator import load_subtitles

        subtitles = load_subtitles(subs_cache)
    else:
        subtitles = subtitles_from_dialogue(timed_lines, lang)
        save_subtitles(subtitles, subs_cache)
        SubtitleGenerator(config).export_srt(
            subtitles, subs_cache.with_suffix(".srt")
        )

    logger.info("  %d legendas (do roteiro, sem Whisper)", len(subtitles.cues))

    output_path.parent.mkdir(parents=True, exist_ok=True)

    if config.hyperframes_enabled:
        composer: DialogueComposer | HyperFramesDialogueComposer = HyperFramesDialogueComposer(
            config
        )
        logger.info("Compositor: HyperFrames (GSAP)")
    else:
        composer = DialogueComposer(config)
        logger.info("Compositor: FFmpeg Ken Burns")

    composer.compose(
        episode=episode,
        timed_lines=timed_lines,
        audio_path=audio_path,
        subtitles=subtitles,
        output_path=output_path,
    )
    return output_path
