#!/usr/bin/env python3
"""
Autovideo-Engine — CLI principal.

Pipeline completo: roteiro → tags → clipes Pexels → legendas Whisper → vídeo final.

Uso:
    python -m autovideo_engine.main --audio narration.mp3 --script roteiro.txt
    python -m autovideo_engine.main --tts edge --script roteiro.txt
    python -m autovideo_engine.main --channel eternal --lang pt --script roteiro.json --assets ./assets/episodes/davi_paulo
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

from autovideo_engine.channels import apply_channel_profile, list_channels
from autovideo_engine.config import Config
from autovideo_engine.modules.audio_utils import (
    mix_narration_with_background,
    probe_duration,
    resolve_audio_path,
)
from autovideo_engine.modules.background_music import BackgroundMusicResolver
from autovideo_engine.modules.pexels_downloader import PexelsDownloader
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
    KokoroTTSError,
    generate_narration as generate_kokoro_narration,
    narration_cache_path as kokoro_cache_path,
)
from autovideo_engine.modules.video_composer import VideoComposer
from autovideo_engine.pipelines.atlas import run_atlas_pipeline
from autovideo_engine.pipelines.eternal import run_eternal_pipeline

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("autovideo")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Autovideo-Engine — documentários faceless automatizados"
    )
    parser.add_argument(
        "--audio",
        nargs="*",
        default=None,
        metavar="AUDIO",
        help="Um ou mais áudios (MP3/WAV). Opcional se usar --tts edge.",
    )
    parser.add_argument("--script", required=True, help="Roteiro (.txt ou .json stock / .json diálogo)")
    parser.add_argument(
        "--channel",
        default="stock",
        choices=list_channels() or ["stock", "eternal"],
        help="Perfil do canal (stock=Pexels, eternal=diálogo bíblico, atlas=narrativa animada)",
    )
    parser.add_argument(
        "--lang",
        default=None,
        choices=("pt", "en"),
        help="Idioma do vídeo (canal eternal: pt ou en)",
    )
    parser.add_argument(
        "--assets",
        default=None,
        metavar="DIR",
        help="Pasta de imagens do episódio (canal eternal)",
    )
    parser.add_argument(
        "--no-hyperframes",
        action="store_true",
        help="Canal eternal: usa Ken Burns FFmpeg em vez de HyperFrames",
    )
    parser.add_argument(
        "--placeholder",
        action="store_true",
        help="Canal eternal: gradiente placeholder quando faltar imagem (padrão on)",
    )
    parser.add_argument(
        "--no-placeholder",
        action="store_true",
        help="Canal eternal: exige imagens .jpg em cada pasta de personagem",
    )
    parser.add_argument(
        "--tts",
        choices=("edge", "gemini", "kokoro"),
        default=None,
        help="TTS para narração (edge, gemini, kokoro=local gratuito)",
    )
    parser.add_argument(
        "--voice",
        default=None,
        metavar="VOICE",
        help="Voz Edge TTS (padrão: en-US-EricNeural ou EDGE_TTS_VOICE no .env)",
    )
    parser.add_argument(
        "--skip-tts",
        action="store_true",
        help="Com --tts edge, reutiliza cache/narration_<roteiro>.mp3 se existir",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Caminho do vídeo final (padrão: ./output/documentary.mp4)",
    )
    parser.add_argument(
        "--skip-analysis",
        action="store_true",
        help="Reutiliza cache/analysis.json existente",
    )
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Reutiliza clipes já baixados em temp_clips/",
    )
    parser.add_argument(
        "--skip-subtitles",
        action="store_true",
        help="Reutiliza cache/subtitles.json existente",
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="Render final acelerado: blocos maiores, Pexels paralelo, ~15–25 min",
    )
    parser.add_argument(
        "--quality",
        action="store_true",
        help="Nitidez YouTube: 4K Pexels, CRF 18, downscale Lanczos, sharpen",
    )
    parser.add_argument(
        "--pro",
        action="store_true",
        help="Edição profissional: Editly GL + color grade (sem Ken Burns/pop)",
    )
    parser.add_argument(
        "--editly",
        action="store_true",
        help="Transições GL via Editly (requer npm install na raiz do projeto)",
    )
    parser.add_argument(
        "--no-editly",
        action="store_true",
        help="Desativa Editly mesmo com --pro (usa crossfade FFmpeg)",
    )
    parser.add_argument(
        "--dynamic",
        action="store_true",
        help="(legado) Alias de --pro",
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="Modo preview rápido: 720p, preset ultrafast, Whisper tiny, 60s",
    )
    parser.add_argument(
        "--no-music",
        action="store_true",
        help="Desativa trilha de fundo neste render",
    )
    parser.add_argument(
        "--preview-duration",
        type=float,
        default=60.0,
        metavar="SEC",
        help="Duração máxima do preview em segundos (0 = vídeo completo em 720p)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    start = time.time()

    config = Config()
    if args.preview:
        max_dur = args.preview_duration if args.preview_duration > 0 else None
        config.apply_preview(max_duration_sec=max_dur)
        logger.info(
            "Modo PREVIEW ativo — 720p | preset ultrafast | Whisper tiny | "
            "duração: %s",
            f"{max_dur:.0f}s" if max_dur else "completa",
        )
    elif args.fast:
        config.apply_fast()
        logger.info(
            "Modo FAST ativo — blocos 12–18s | Pexels x%d | Whisper tiny",
            config.pexels_parallel_workers,
        )

    if args.quality:
        config.apply_quality()
        logger.info(
            "Modo QUALITY — 4K Pexels | CRF %d | Lanczos + sharpen",
            config.video_crf,
        )
    if args.pro or args.dynamic:
        config.apply_pro()
        logger.info(
            "Modo PRO — blocos 10–14s | Editly GL | color grade | sem efeitos tremidos",
        )

    if args.editly:
        config.editly_enabled = True
    if args.no_editly:
        config.editly_enabled = False
        config.crossfade_enabled = True

    if args.no_music:
        config.background_music_enabled = False

    if args.tts:
        config.tts_provider = args.tts
    if args.voice:
        config.edge_voice = args.voice
    if args.lang:
        config.lang = args.lang

    try:
        pipeline = apply_channel_profile(config, args.channel)
    except ValueError as exc:
        logger.error("%s", exc)
        return 1

    if pipeline == "dialogue":
        config.tts_provider = ""
        if args.quality:
            config.video_crf = 18
            config.sharpen_enabled = True
        if args.preview:
            config.apply_preview(
                max_duration_sec=args.preview_duration if args.preview_duration > 0 else None
            )
        if args.no_music:
            config.background_music_enabled = False
        if args.no_hyperframes:
            config.hyperframes_enabled = False
        if args.placeholder:
            config.hyperframes_placeholder = True
        if args.no_placeholder:
            config.hyperframes_placeholder = False
        if args.preview:
            config.hyperframes_quality = "draft"

        try:
            config.validate()
        except EnvironmentError as exc:
            logger.error("%s", exc)
            return 1

        script_path = Path(args.script).resolve()
        if not script_path.exists():
            logger.error("Roteiro não encontrado: %s", script_path)
            return 1

        lang = config.lang
        meta = json.loads(script_path.read_text(encoding="utf-8"))
        episode_id = meta.get("episode") or script_path.stem

        if args.assets:
            assets_dir = Path(args.assets).resolve()
        else:
            assets_dir = Path("./assets/episodes") / episode_id

        if args.output:
            output_path = Path(args.output)
        elif args.preview:
            output_path = config.output_dir / f"preview_{episode_id}_{lang}.mp4"
        else:
            output_path = config.output_dir / "eternal" / f"{episode_id}_{lang}.mp4"

        logger.info(
            "Canal ETERNAL — %s | idioma=%s | assets=%s",
            args.channel,
            lang,
            assets_dir,
        )
        try:
            run_eternal_pipeline(
                config,
                script_path,
                output_path,
                lang=lang,
                assets_dir=assets_dir,
                skip_tts=args.skip_tts,
                skip_subtitles=args.skip_subtitles,
                no_music=args.no_music,
            )
        except Exception as exc:
            logger.error("Falha no pipeline eternal: %s", exc, exc_info=True)
            return 1

        elapsed = time.time() - start
        logger.info("✓ Pipeline concluído em %.1f min → %s", elapsed / 60, output_path)
        return 0

    if pipeline == "atlas":
        config.tts_provider = ""
        if args.quality:
            config.video_crf = 18
            config.sharpen_enabled = True
        if args.preview:
            config.apply_preview(
                max_duration_sec=args.preview_duration if args.preview_duration > 0 else None
            )
        if args.no_music:
            config.background_music_enabled = False

        try:
            config.validate()
        except EnvironmentError as exc:
            logger.error("%s", exc)
            return 1

        script_path = Path(args.script).resolve()
        if not script_path.exists():
            logger.error("Roteiro não encontrado: %s", script_path)
            return 1

        external_audio: Path | None = None
        if args.audio:
            external_audio = Path(args.audio[0]).resolve()
            if not external_audio.exists():
                logger.error("Áudio não encontrado: %s", external_audio)
                return 1

        lang = config.lang
        meta = json.loads(script_path.read_text(encoding="utf-8"))
        episode_id = meta.get("episode") or script_path.stem.replace(f".{lang}", "")

        if args.output:
            output_path = Path(args.output)
        elif args.preview:
            output_path = config.output_dir / f"preview_{episode_id}_{lang}.mp4"
        else:
            output_path = config.output_dir / "atlas" / f"{episode_id}_{lang}.mp4"

        logger.info(
            "Canal ATLAS — %s | idioma=%s | episódio=%s",
            args.channel,
            lang,
            episode_id,
        )
        try:
            run_atlas_pipeline(
                config,
                script_path,
                output_path,
                lang=lang,
                skip_tts=args.skip_tts,
                skip_subtitles=args.skip_subtitles,
                no_music=args.no_music,
                external_audio=external_audio,
            )
        except Exception as exc:
            logger.error("Falha no pipeline atlas: %s", exc, exc_info=True)
            return 1

        elapsed = time.time() - start
        logger.info("✓ Pipeline concluído em %.1f min → %s", elapsed / 60, output_path)
        return 0

    try:
        config.validate()
    except EnvironmentError as exc:
        logger.error("%s", exc)
        return 1

    script_path = Path(args.script).resolve()
    if not script_path.exists():
        logger.error("Roteiro não encontrado: %s", script_path)
        return 1

    if is_stock_script(script_path):
        load_stock_script(script_path).apply_to_config(config)

    use_tts = config.tts_provider in ("edge", "kokoro")
    if not use_tts and not args.audio:
        logger.error("Informe --audio ou --tts edge|kokoro.")
        return 1

    if args.output:
        output_path = Path(args.output)
    elif args.preview:
        output_path = config.output_dir / "preview.mp4"
    else:
        output_path = config.output_dir / "documentary.mp4"

    # ── Etapa 0: Narração (Edge TTS ou áudio externo) ─────────────────────
    narration_path: Path
    if use_tts:
        if config.tts_provider == "kokoro":
            tts_cache = kokoro_cache_path(config.cache_dir, script_path)
            gen_fn = generate_kokoro_narration
            tts_label = "Kokoro"
        else:
            tts_cache = narration_cache_path(config.cache_dir, script_path)
            gen_fn = generate_narration
            tts_label = "Edge"
        if args.skip_tts and tts_cache.exists():
            logger.info("Etapa 0 — Reutilizando narração em cache: %s", tts_cache)
            narration_path = tts_cache
        else:
            logger.info("Etapa 0 — Gerando narração com %s TTS...", tts_label)
            try:
                if config.tts_provider == "kokoro":
                    narration_path = gen_fn(
                        script_path=script_path,
                        output_path=tts_cache,
                        lang=config.lang,
                        voice=config.kokoro_voice_en if config.lang == "en" else config.kokoro_voice_pt,
                        speed=config.kokoro_speed,
                    )
                else:
                    narration_path = gen_fn(
                        script_path=script_path,
                        output_path=tts_cache,
                        voice=config.edge_voice,
                        rate=config.edge_rate,
                    )
            except (RuntimeError, ValueError, KokoroTTSError) as exc:
                logger.error("%s", exc)
                return 1
    else:
        audio_paths = [Path(p).resolve() for p in args.audio]
        for path in audio_paths:
            if not path.exists():
                logger.error("Áudio não encontrado: %s", path)
                return 1
        try:
            narration_path = resolve_audio_path(audio_paths, config.cache_dir)
        except Exception as exc:
            logger.error("Falha ao unir áudios: %s", exc)
            return 1

    audio_path = narration_path
    if config.background_music_enabled:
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
                logger.warning("Mixagem de trilha falhou, usando só narração: %s", exc)
                audio_path = narration_path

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
    srt_path = subtitles_cache.with_suffix(".srt")

    # ── Etapa 1: Análise do roteiro ──────────────────────────────────────
    if args.skip_analysis and analysis_cache.exists():
        logger.info("Etapa 1 — Carregando análise em cache...")
        analysis = load_analysis(analysis_cache)
    elif is_stock_script(script_path):
        logger.info("Etapa 1 — Roteiro JSON stock (cenas + keywords do arquivo)...")
        analyzer = ScriptAnalyzer(config)
        max_analyze = config.preview_max_duration_sec if config.preview_mode else None
        analysis = resolve_stock_analysis(
            script_path, config, analyzer=analyzer, max_duration_sec=max_analyze
        )
        save_analysis(analysis, analysis_cache)
    else:
        logger.info("Etapa 1 — Analisando roteiro e gerando tags...")
        script_text = script_path.read_text(encoding="utf-8")
        analyzer = ScriptAnalyzer(config)
        max_analyze = config.preview_max_duration_sec if config.preview_mode else None
        analysis = analyzer.analyze(script_text, max_duration_sec=max_analyze)
        save_analysis(analysis, analysis_cache)

    logger.info(
        "  %d blocos | duração estimada: %.1fs",
        len(analysis.blocks),
        analysis.total_estimated_duration_sec,
    )

    # ── Etapa 2: Download Pexels ───────────────────────────────────────────
    if args.skip_download and config.temp_clips_dir.exists():
        logger.info("Etapa 2 — Reutilizando clipes em %s", config.temp_clips_dir)
        from autovideo_engine.modules.pexels_downloader import DownloadedClip

        clips = []
        for block in analysis.blocks:
            clip_path = config.temp_clips_dir / f"block_{block.id:03d}.mp4"
            if not clip_path.exists():
                logger.error("Clipe em cache ausente: %s", clip_path)
                return 1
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
        logger.info("Etapa 2 — Baixando vídeos do Pexels...")
        downloader = PexelsDownloader(config)
        clips = downloader.download_all(analysis)

    # ── Etapa 3: Legendas Whisper ──────────────────────────────────────────
    if args.skip_subtitles and subtitles_cache.exists():
        logger.info("Etapa 3 — Carregando legendas em cache...")
        subtitles = load_subtitles(subtitles_cache)
    else:
        logger.info("Etapa 3 — Gerando legendas com Whisper...")
        subtitle_gen = SubtitleGenerator(config)
        max_sub_dur = config.preview_max_duration_sec if config.preview_mode else None
        subtitles = subtitle_gen.transcribe(narration_path, max_duration_sec=max_sub_dur)
        save_subtitles(subtitles, subtitles_cache)
        subtitle_gen.export_srt(subtitles, srt_path)

    logger.info("  %d cues de legenda gerados", len(subtitles.cues))

    # ── Etapa 4: Composição final ──────────────────────────────────────────
    logger.info("Etapa 4 — Compondo e renderizando vídeo...")
    composer = VideoComposer(config)
    try:
        composer.compose(
            audio_path=audio_path,
            analysis=analysis,
            clips=clips,
            subtitles=subtitles,
            output_path=output_path,
        )
    except Exception as exc:
        logger.error("Falha na composição: %s", exc, exc_info=True)
        return 1

    elapsed = time.time() - start
    logger.info("✓ Pipeline concluído em %.1f min → %s", elapsed / 60, output_path)

    if elapsed > 600:
        logger.warning(
            "Tempo total excedeu 10 min (%.1f min). "
            "Considere --skip-analysis/--skip-download em re-runs ou modelo Whisper menor.",
            elapsed / 60,
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
