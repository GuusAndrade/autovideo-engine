"""API unificada para executar pipelines (CLI, UI, automações)."""

from __future__ import annotations

import json
import logging
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from autovideo_engine.channels import apply_channel_profile, list_channels
from autovideo_engine.config import Config
from autovideo_engine.modules.audio_utils import (
    mix_narration_with_background,
    probe_duration,
    resolve_audio_path,
)
from autovideo_engine.modules.background_music import BackgroundMusicResolver
from autovideo_engine.modules.pexels_downloader import DownloadedClip, PexelsDownloader
from autovideo_engine.modules.script_analyzer import (
    ScriptAnalyzer,
    load_analysis,
    save_analysis,
)
from autovideo_engine.modules.stock_script_parser import (
    is_stock_script,
    load_stock_script,
    resolve_stock_analysis,
    scaled_music_volume,
)
from autovideo_engine.modules.subtitle_generator import (
    SubtitleGenerator,
    load_subtitles,
    save_subtitles,
)
from autovideo_engine.modules.tts_edge import generate_narration, narration_cache_path
from autovideo_engine.modules.tts_kokoro import (
    generate_narration as generate_kokoro_narration,
    narration_cache_path as kokoro_cache_path,
)
from autovideo_engine.modules.video_composer import VideoComposer
from autovideo_engine.pipelines.atlas import run_atlas_pipeline
from autovideo_engine.pipelines.eternal import run_eternal_pipeline

logger = logging.getLogger(__name__)

PIPELINE_MODES = {
    "stock": {
        "label": "Stock — banco de vídeos (Pexels)",
        "channels": ["stock"],
        "script_ext": ".json",
        "needs_audio_or_tts": True,
    },
    "atlas": {
        "label": "Atlas — narrativa animada",
        "channels": ["atlas"],
        "script_ext": ".json",
        "needs_audio_or_tts": False,
    },
    "eternal": {
        "label": "Eternal — diálogo com imagens",
        "channels": ["eternal"],
        "script_ext": ".json",
        "needs_audio_or_tts": False,
    },
}


@dataclass
class PipelineRequest:
    """Parâmetros de um job de renderização."""

    mode: str  # stock | atlas | eternal
    channel: str
    script_path: Path
    lang: str = "en"
    audio_path: Path | None = None
    music_path: Path | None = None
    assets_dir: Path | None = None
    output_path: Path | None = None
    preview: bool = False
    preview_duration: float = 60.0
    quality: bool = False
    fast: bool = False
    no_music: bool = False
    tts_provider: str = ""  # "" | edge | gemini
    skip_tts: bool = False
    skip_analysis: bool = False
    skip_download: bool = False
    skip_subtitles: bool = False
    job_dir: Path | None = None


@dataclass
class PipelineResult:
    success: bool
    output_path: Path | None = None
    log: str = ""
    elapsed_sec: float = 0.0
    error: str | None = None


class _LogBuffer(logging.Handler):
  def __init__(self) -> None:
      super().__init__(logging.INFO)
      self.lines: list[str] = []

  def emit(self, record: logging.LogRecord) -> None:
      self.lines.append(self.format(record))

  def text(self) -> str:
      return "\n".join(self.lines)


def _prepare_job_dir(request: PipelineRequest) -> Path:
    base = Path("./cache/ui_jobs")
    job_dir = request.job_dir or (base / uuid.uuid4().hex[:12])
    job_dir.mkdir(parents=True, exist_ok=True)
    return job_dir


def _apply_music_override(config: Config, music_path: Path, job_dir: Path) -> None:
    music_dir = job_dir / "music"
    music_dir.mkdir(parents=True, exist_ok=True)
    dest = music_dir / f"track{music_path.suffix.lower() or '.mp3'}"
    if music_path.resolve() != dest.resolve():
        shutil.copy2(music_path, dest)
    config.background_music_enabled = True
    config.background_music_dir = music_dir
    config.background_music_subdir = None


def _build_config(request: PipelineRequest, job_dir: Path) -> tuple[Config, str]:
    config = Config()
    if request.preview:
        max_dur = request.preview_duration if request.preview_duration > 0 else None
        config.apply_preview(max_duration_sec=max_dur)
    elif request.fast:
        config.apply_fast()
    if request.quality:
        config.apply_quality()
    if request.no_music:
        config.background_music_enabled = False
    if request.music_path and not request.no_music:
        _apply_music_override(config, request.music_path, job_dir)
    if request.tts_provider:
        config.tts_provider = request.tts_provider
    config.lang = request.lang
    pipeline = apply_channel_profile(config, request.channel)
    return config, pipeline


def run_pipeline(request: PipelineRequest) -> PipelineResult:
    """Executa o pipeline escolhido e retorna resultado + log."""
    start = time.time()
    log_handler = _LogBuffer()
    log_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S"))
    root = logging.getLogger()
    prev_level = root.level
    root.setLevel(logging.INFO)
    root.addHandler(log_handler)

    output_path: Path | None = None
    error: str | None = None

    try:
        if request.mode not in PIPELINE_MODES:
            raise ValueError(f"Modo inválido: {request.mode}")
        if not request.script_path.exists():
            raise FileNotFoundError(f"Roteiro não encontrado: {request.script_path}")

        job_dir = _prepare_job_dir(request)
        config, pipeline = _build_config(request, job_dir)

        if pipeline == "dialogue":
            output_path = _run_eternal(config, request)
        elif pipeline == "atlas":
            output_path = _run_atlas(config, request)
        else:
            output_path = _run_stock(config, request)

        elapsed = time.time() - start
        logger.info("✓ Concluído em %.1f min → %s", elapsed / 60, output_path)
        return PipelineResult(
            success=True,
            output_path=output_path,
            log=log_handler.text(),
            elapsed_sec=elapsed,
        )
    except Exception as exc:
        elapsed = time.time() - start
        logger.error("Falha: %s", exc, exc_info=True)
        error = str(exc)
        return PipelineResult(
            success=False,
            output_path=output_path,
            log=log_handler.text(),
            elapsed_sec=elapsed,
            error=error,
        )
    finally:
        root.removeHandler(log_handler)
        root.setLevel(prev_level)


def _run_atlas(config: Config, request: PipelineRequest) -> Path:
    if request.tts_provider:
        config.tts_provider = request.tts_provider
    if request.quality:
        config.video_crf = 18
        config.sharpen_enabled = True
    config.validate()

    script_path = request.script_path.resolve()
    meta = json.loads(script_path.read_text(encoding="utf-8"))
    episode_id = meta.get("episode") or script_path.stem.replace(f".{request.lang}", "")

    if request.output_path:
        output_path = request.output_path
    elif request.preview:
        output_path = config.output_dir / "atlas" / f"preview_{episode_id}_{request.lang}.mp4"
    else:
        output_path = config.output_dir / "atlas" / f"{episode_id}_{request.lang}.mp4"

    external_audio = request.audio_path.resolve() if request.audio_path else None
    logger.info(
        "Atlas — %s | idioma=%s | episódio=%s",
        request.channel,
        request.lang,
        episode_id,
    )
    return run_atlas_pipeline(
        config,
        script_path,
        output_path,
        lang=request.lang,
        skip_tts=request.skip_tts,
        skip_subtitles=request.skip_subtitles,
        no_music=request.no_music,
        external_audio=external_audio,
    )


def _run_eternal(config: Config, request: PipelineRequest) -> Path:
    if request.quality:
        config.video_crf = 18
        config.sharpen_enabled = True
    config.validate()

    script_path = request.script_path.resolve()
    meta = json.loads(script_path.read_text(encoding="utf-8"))
    episode_id = meta.get("episode") or script_path.stem

    if request.assets_dir:
        assets_dir = request.assets_dir.resolve()
    else:
        assets_dir = Path("./assets/episodes") / episode_id

    if request.output_path:
        output_path = request.output_path
    elif request.preview:
        output_path = config.output_dir / f"preview_{episode_id}_{request.lang}.mp4"
    else:
        output_path = config.output_dir / "eternal" / f"{episode_id}_{request.lang}.mp4"

    logger.info("Eternal — %s | idioma=%s | assets=%s", request.channel, request.lang, assets_dir)
    return run_eternal_pipeline(
        config,
        script_path,
        output_path,
        lang=request.lang,
        assets_dir=assets_dir,
        skip_tts=request.skip_tts,
        skip_subtitles=request.skip_subtitles,
        no_music=request.no_music,
    )


def _run_stock(config: Config, request: PipelineRequest) -> Path:
    config.validate()
    script_path = request.script_path.resolve()

    if is_stock_script(script_path):
        load_stock_script(script_path).apply_to_config(config)
        if request.tts_provider:
            config.tts_provider = request.tts_provider

    use_tts = (request.tts_provider or config.tts_provider) in ("edge", "kokoro")
    if not use_tts and not request.audio_path:
        raise ValueError("Stock: envie narração (MP3) ou ative TTS Edge/Kokoro.")

    if request.output_path:
        output_path = request.output_path
    elif request.preview:
        output_path = config.output_dir / "stock" / "preview.mp4"
    else:
        output_path = config.output_dir / "stock" / f"{script_path.stem}.mp4"

    if use_tts:
        provider = request.tts_provider or config.tts_provider
        if provider == "kokoro":
            tts_cache = kokoro_cache_path(config.cache_dir, script_path)
            if request.skip_tts and tts_cache.exists():
                logger.info("Reutilizando narração Kokoro em cache: %s", tts_cache)
                narration_path = tts_cache
            else:
                logger.info("Gerando narração com Kokoro TTS...")
                narration_path = generate_kokoro_narration(
                    script_path=script_path,
                    output_path=tts_cache,
                    lang=request.lang,
                    voice=config.kokoro_voice_en if request.lang == "en" else config.kokoro_voice_pt,
                    speed=config.kokoro_speed,
                )
        else:
            tts_cache = narration_cache_path(config.cache_dir, script_path)
            if request.skip_tts and tts_cache.exists():
                logger.info("Reutilizando narração em cache: %s", tts_cache)
                narration_path = tts_cache
            else:
                logger.info("Gerando narração com Edge TTS...")
                narration_path = generate_narration(
                    script_path=script_path,
                    output_path=tts_cache,
                    voice=config.edge_voice,
                    rate=config.edge_rate,
                )
    else:
        narration_path = resolve_audio_path([request.audio_path.resolve()], config.cache_dir)

    audio_path = narration_path
    if config.background_music_enabled and not request.no_music:
        bg_track = BackgroundMusicResolver(config).resolve()
        if bg_track:
            mixed_path = config.cache_dir / "narration_with_music.m4a"
            try:
                duration = probe_duration(narration_path)
                music_vol = config.background_music_volume
                if is_stock_script(script_path):
                    music_vol = scaled_music_volume(
                        music_vol, load_stock_script(script_path)
                    )
                audio_path = mix_narration_with_background(
                    narration_path,
                    bg_track,
                    mixed_path,
                    background_volume=music_vol,
                    duration_sec=duration,
                )
            except Exception as exc:
                logger.warning("Mixagem de trilha falhou: %s", exc)

    analysis_cache = (
        config.cache_dir / "analysis_preview.json"
        if config.preview_mode
        else config.cache_dir / "analysis.json"
    )
    subtitles_cache = (
        config.cache_dir / "subtitles_preview.json"
        if config.preview_mode
        else config.cache_dir / "subtitles.json"
    )

    if request.skip_analysis and analysis_cache.exists():
        logger.info("Carregando análise em cache...")
        analysis = load_analysis(analysis_cache)
    elif is_stock_script(script_path):
        logger.info("Roteiro JSON stock — usando cenas e keywords do arquivo...")
        analyzer = ScriptAnalyzer(config)
        max_analyze = config.preview_max_duration_sec if config.preview_mode else None
        analysis = resolve_stock_analysis(
            script_path, config, analyzer=analyzer, max_duration_sec=max_analyze
        )
        save_analysis(analysis, analysis_cache)
    else:
        logger.info("Analisando roteiro e gerando tags Pexels...")
        script_text = script_path.read_text(encoding="utf-8")
        analyzer = ScriptAnalyzer(config)
        max_analyze = config.preview_max_duration_sec if config.preview_mode else None
        analysis = analyzer.analyze(script_text, max_duration_sec=max_analyze)
        save_analysis(analysis, analysis_cache)

    logger.info(
        "%d blocos | duração estimada: %.1fs",
        len(analysis.blocks),
        analysis.total_estimated_duration_sec,
    )

    if request.skip_download and config.temp_clips_dir.exists():
        logger.info("Reutilizando clipes em %s", config.temp_clips_dir)
        clips: list[DownloadedClip] = []
        for block in analysis.blocks:
            clip_path = config.temp_clips_dir / f"block_{block.id:03d}.mp4"
            if not clip_path.exists():
                raise FileNotFoundError(f"Clipe em cache ausente: {clip_path}")
            secondary = config.temp_clips_dir / f"block_{block.id:03d}_b.mp4"
            clips.append(
                DownloadedClip(
                    block_id=block.id,
                    file_path=clip_path,
                    keyword_used="cached",
                    secondary_path=secondary if secondary.exists() else None,
                )
            )
    else:
        logger.info("Baixando vídeos do Pexels...")
        clips = PexelsDownloader(config).download_all(analysis)

    if request.skip_subtitles and subtitles_cache.exists():
        logger.info("Carregando legendas em cache...")
        subtitles = load_subtitles(subtitles_cache)
    else:
        logger.info("Gerando legendas com Whisper...")
        subtitle_gen = SubtitleGenerator(config)
        max_sub = config.preview_max_duration_sec if config.preview_mode else None
        subtitles = subtitle_gen.transcribe(narration_path, max_duration_sec=max_sub)
        save_subtitles(subtitles, subtitles_cache)
        subtitle_gen.export_srt(subtitles, subtitles_cache.with_suffix(".srt"))

    logger.info("%d cues de legenda", len(subtitles.cues))
    logger.info("Compondo vídeo final...")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    VideoComposer(config).compose(
        audio_path=audio_path,
        analysis=analysis,
        clips=clips,
        subtitles=subtitles,
        output_path=output_path,
    )
    return output_path


def channels_for_mode(mode: str) -> list[str]:
    info = PIPELINE_MODES.get(mode, {})
    allowed = info.get("channels", [])
    available = list_channels()
    return [c for c in allowed if c in available] or available
