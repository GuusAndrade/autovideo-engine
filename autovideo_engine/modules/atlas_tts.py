"""TTS narrado para episódios Atlas — Edge ou Gemini."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path

from autovideo_engine.modules.atlas_parser import AtlasEpisode, TimedAtlasScene
from autovideo_engine.modules.audio_utils import concat_audio_ffmpeg, probe_duration
from autovideo_engine.modules.tts_edge import prepare_script_for_tts
from autovideo_engine.modules.tts_gemini import synthesize_gemini_tts
from autovideo_engine.modules.tts_kokoro import KokoroTTSError, synthesize_kokoro

logger = logging.getLogger(__name__)


async def _synthesize_edge(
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


def _resolve_tts_provider(episode: AtlasEpisode, config_provider: str, gemini_api_key: str) -> str:
    provider = episode.narrator.tts_provider or config_provider or "edge"
    if provider == "gemini" and not gemini_api_key:
        logger.warning(
            "GEMINI_API_KEY ausente — usando Edge TTS. "
            "Adicione a chave em .env para voz Gemini."
        )
        return "edge"
    return provider


def _save_timing(
    work_dir: Path,
    timed_scenes: list[TimedAtlasScene],
    merged: Path,
    provider: str,
) -> tuple[Path, list[TimedAtlasScene]]:
    timing_path = work_dir / "timing.json"
    timing_path.write_text(
        json.dumps(
            [
                {
                    "index": s.index,
                    "text": s.text,
                    "background": s.background,
                    "emotion": s.emotion,
                    "camera": s.camera,
                    "chapter": s.chapter,
                    "start": s.start,
                    "end": s.end,
                }
                for s in timed_scenes
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    total = probe_duration(merged)
    logger.info(
        "Narração Atlas (%s): %s | %d cenas | %.1fs",
        provider,
        merged.name,
        len(timed_scenes),
        total,
    )
    return merged, timed_scenes


def build_timed_scenes_from_external_audio(
    episode: AtlasEpisode,
    audio_path: Path,
) -> tuple[Path, list[TimedAtlasScene]]:
    """Distribui duração do áudio contínuo entre cenas (proporcional às palavras)."""
    audio_path = audio_path.resolve()
    total = probe_duration(audio_path)
    total_words = sum(len(s.text.split()) for s in episode.scenes) or 1

    timed_scenes: list[TimedAtlasScene] = []
    t = 0.0
    for scene in episode.scenes:
        words = len(scene.text.split())
        dur = total * (words / total_words)
        timed_scenes.append(
            TimedAtlasScene(
                index=scene.index,
                text=scene.text,
                background=scene.background,
                emotion=scene.emotion,
                camera=scene.camera,
                chapter=scene.chapter,
                start=t,
                end=t + dur,
                audio_path=audio_path,
            )
        )
        t += dur

    logger.info(
        "Timeline externa: %s | %d cenas | %.1fs",
        audio_path.name,
        len(timed_scenes),
        total,
    )
    return audio_path, timed_scenes


def _generate_gemini_batch(
    episode: AtlasEpisode,
    work_dir: Path,
    *,
    gemini_api_key: str,
    pause_sec: float,
) -> tuple[Path, list[TimedAtlasScene]]:
    """Uma única chamada Gemini para o roteiro inteiro (economiza quota)."""
    narrator = episode.narrator
    voice = narrator.gemini_voice_for_lang(episode.lang)
    style = narrator.gemini_style_for_lang(episode.lang)
    model = narrator.gemini_model
    merged = work_dir / "narration_full.mp3"

    if merged.exists() and merged.stat().st_size > 1024:
        total = probe_duration(merged)
    else:
        full_text = "\n\n".join(scene.text for scene in episode.scenes)
        logger.info(
            "Gemini TTS batch: 1 chamada para %d cenas (%d palavras)",
            len(episode.scenes),
            len(full_text.split()),
        )
        synthesize_gemini_tts(
            full_text,
            merged,
            api_key=gemini_api_key,
            voice=voice,
            lang=episode.lang,
            model=model,
            style_prompt=style,
        )
        total = probe_duration(merged)

    total_words = sum(len(s.text.split()) for s in episode.scenes) or 1
    pause_total = pause_sec * max(0, len(episode.scenes) - 1)
    speech_duration = max(0.1, total - pause_total)

    timed_scenes: list[TimedAtlasScene] = []
    t = 0.0
    for i, scene in enumerate(episode.scenes):
        words = len(scene.text.split())
        dur = speech_duration * (words / total_words)
        timed_scenes.append(
            TimedAtlasScene(
                index=scene.index,
                text=scene.text,
                background=scene.background,
                emotion=scene.emotion,
                camera=scene.camera,
                chapter=scene.chapter,
                start=t,
                end=t + dur,
                audio_path=merged,
            )
        )
        t += dur
        if pause_sec > 0 and i < len(episode.scenes) - 1:
            t += pause_sec

    return merged, timed_scenes


def _generate_gemini_per_scene(
    episode: AtlasEpisode,
    work_dir: Path,
    *,
    gemini_api_key: str,
    pause_sec: float,
) -> tuple[Path, list[TimedAtlasScene]]:
    narrator = episode.narrator
    voice = narrator.gemini_voice_for_lang(episode.lang)
    style = narrator.gemini_style_for_lang(episode.lang)
    model = narrator.gemini_model
    scenes_dir = work_dir / "scenes"
    scenes_dir.mkdir(parents=True, exist_ok=True)
    delay_sec = float(os.getenv("GEMINI_TTS_DELAY_SEC", "21"))

    for i, scene in enumerate(episode.scenes):
        out = scenes_dir / f"{scene.index:03d}.mp3"
        if out.exists() and out.stat().st_size > 512:
            logger.info("  [%03d] cache Gemini (%s)", scene.index, out.name)
            continue
        logger.info(
            "  [%03d] %s Gemini (%s | %s)...",
            scene.index,
            narrator.name,
            model,
            voice,
        )
        synthesize_gemini_tts(
            scene.text,
            out,
            api_key=gemini_api_key,
            voice=voice,
            lang=episode.lang,
            model=model,
            style_prompt=style,
        )
        if i < len(episode.scenes) - 1:
            time.sleep(delay_sec)

    return _build_timed_from_scene_files(episode, scenes_dir, work_dir / "narration_full.mp3", pause_sec)


def _build_timed_from_scene_files(
    episode: AtlasEpisode,
    scenes_dir: Path,
    merged: Path,
    pause_sec: float,
) -> tuple[Path, list[TimedAtlasScene]]:
    line_files: list[Path] = []
    timed_scenes: list[TimedAtlasScene] = []
    t = 0.0

    for scene in episode.scenes:
        out = scenes_dir / f"{scene.index:03d}.mp3"
        if not out.exists():
            raise RuntimeError(f"Áudio da cena {scene.index} não gerado: {out}")
        dur = probe_duration(out)
        timed_scenes.append(
            TimedAtlasScene(
                index=scene.index,
                text=scene.text,
                background=scene.background,
                emotion=scene.emotion,
                camera=scene.camera,
                chapter=scene.chapter,
                start=t,
                end=t + dur,
                audio_path=out,
            )
        )
        line_files.append(out)
        t += dur
        if pause_sec > 0 and scene.index < len(episode.scenes):
            t += pause_sec

    concat_audio_ffmpeg(line_files, merged, pause_sec=pause_sec)
    return merged, timed_scenes


def _generate_edge(
    episode: AtlasEpisode,
    work_dir: Path,
    *,
    rate: str,
    pitch: str,
    volume: str,
    pause_sec: float,
) -> tuple[Path, list[TimedAtlasScene]]:
    narrator = episode.narrator
    voice = narrator.voice_for_lang(episode.lang)
    line_rate, line_pitch, line_volume = narrator.tts_params_for_lang(
        episode.lang,
        default_rate=rate,
        default_pitch=pitch,
        default_volume=volume,
    )
    scenes_dir = work_dir / "scenes"
    scenes_dir.mkdir(parents=True, exist_ok=True)

    async def _run_all() -> None:
        for scene in episode.scenes:
            out = scenes_dir / f"{scene.index:03d}.mp3"
            if out.exists() and out.stat().st_size > 512:
                logger.info("  [%03d] cache Edge (%s)", scene.index, out.name)
                continue
            logger.info(
                "  [%03d] %s Edge (%s | rate=%s pitch=%s)...",
                scene.index,
                narrator.name,
                voice,
                line_rate,
                line_pitch,
            )
            await _synthesize_edge(
                scene.text,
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

    return _build_timed_from_scene_files(
        episode, scenes_dir, work_dir / "narration_full.mp3", pause_sec
    )


def _generate_kokoro(
    episode: AtlasEpisode,
    work_dir: Path,
    *,
    pause_sec: float,
    speed: float = 1.0,
) -> tuple[Path, list[TimedAtlasScene]]:
    narrator = episode.narrator
    voice = narrator.kokoro_voice_for_lang(episode.lang)
    scenes_dir = work_dir / "scenes"
    scenes_dir.mkdir(parents=True, exist_ok=True)

    for scene in episode.scenes:
        out = scenes_dir / f"{scene.index:03d}.mp3"
        if out.exists() and out.stat().st_size > 512:
            logger.info("  [%03d] cache Kokoro (%s)", scene.index, out.name)
            continue
        logger.info(
            "  [%03d] %s Kokoro (voz=%s | lang=%s)...",
            scene.index,
            narrator.name,
            voice,
            episode.lang,
        )
        synthesize_kokoro(
            scene.text,
            out,
            lang=episode.lang,
            voice=voice,
            speed=speed,
        )

    return _build_timed_from_scene_files(
        episode, scenes_dir, work_dir / "narration_full.mp3", pause_sec
    )


def generate_atlas_audio(
    episode: AtlasEpisode,
    cache_dir: Path,
    *,
    rate: str = "+0%",
    pitch: str = "+0Hz",
    volume: str = "+0%",
    pause_sec: float = 0.25,
    skip_if_cached: bool = False,
    tts_provider: str = "edge",
    gemini_api_key: str = "",
) -> tuple[Path, list[TimedAtlasScene]]:
    provider = _resolve_tts_provider(episode, tts_provider, gemini_api_key)
    work_dir = cache_dir / "atlas" / episode.episode_id / episode.lang / provider
    merged = work_dir / "narration_full.mp3"
    timing_path = work_dir / "timing.json"

    if skip_if_cached and merged.exists() and merged.stat().st_size > 1024 and timing_path.exists():
        raw = json.loads(timing_path.read_text(encoding="utf-8"))
        timed = [
            TimedAtlasScene(
                index=r["index"],
                text=r["text"],
                background=r["background"],
                emotion=r["emotion"],
                camera=r["camera"],
                chapter=r.get("chapter"),
                start=r["start"],
                end=r["end"],
            )
            for r in raw
        ]
        logger.info("Narração Atlas em cache (%s): %s (%d cenas)", provider, merged, len(timed))
        return merged, timed

    if provider == "gemini":
        use_batch = os.getenv("GEMINI_TTS_BATCH", "1") != "0"
        try:
            if use_batch:
                merged, timed = _generate_gemini_batch(
                    episode, work_dir, gemini_api_key=gemini_api_key, pause_sec=pause_sec
                )
            else:
                merged, timed = _generate_gemini_per_scene(
                    episode, work_dir, gemini_api_key=gemini_api_key, pause_sec=pause_sec
                )
            return _save_timing(work_dir, timed, merged, provider)
        except Exception as exc:
            if "429" not in str(exc) and "RESOURCE_EXHAUSTED" not in str(exc):
                raise
            logger.warning("Quota Gemini esgotada — fallback para Kokoro TTS.")
            provider = "kokoro"
            work_dir = cache_dir / "atlas" / episode.episode_id / episode.lang / provider

    if provider == "kokoro":
        try:
            speed = float(os.getenv("KOKORO_SPEED", "1.0"))
            merged, timed = _generate_kokoro(
                episode, work_dir, pause_sec=pause_sec, speed=speed
            )
            return _save_timing(work_dir, timed, merged, provider)
        except KokoroTTSError as exc:
            logger.warning("Kokoro indisponível (%s) — fallback para Edge TTS.", exc)
            provider = "edge"
            work_dir = cache_dir / "atlas" / episode.episode_id / episode.lang / provider

    merged, timed = _generate_edge(
        episode,
        work_dir,
        rate=rate,
        pitch=pitch,
        volume=volume,
        pause_sec=pause_sec,
    )
    return _save_timing(work_dir, timed, merged, provider)
