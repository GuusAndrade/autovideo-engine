"""
Narração via Kokoro-82M (local, gratuito, Apache 2.0).

Modos:
  1. HTTP — Kokoro-FastAPI (recomendado; funciona em Python 3.9+)
     ./scripts/start_kokoro.sh  →  http://127.0.0.1:8880
  2. Biblioteca pip `kokoro` (opcional; requer Python 3.10+)
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path

import requests

from autovideo_engine.modules.audio_utils import TimedAudioSegment, concat_timed_segments
from autovideo_engine.modules.stock_script_parser import (
    StockScript,
    is_stock_script,
    load_stock_script,
    parse_tts_rate,
    resolve_narration_text,
)
from autovideo_engine.modules.tts_edge import prepare_script_for_tts

logger = logging.getLogger(__name__)

KOKORO_SAMPLE_RATE = 24_000

# Códigos de idioma do Kokoro
LANG_CODES = {
    "en": "a",
    "pt": "p",
    "es": "e",
    "fr": "f",
    "hi": "h",
    "it": "i",
    "ja": "j",
    "zh": "z",
}

DEFAULT_VOICES = {
    "en": "am_michael",
    "pt": "pm_alex",
}


class KokoroTTSError(Exception):
    """Falha na síntese Kokoro."""


def kokoro_api_url() -> str:
    return os.getenv("KOKORO_TTS_URL", "http://127.0.0.1:8880/v1/audio/speech").rstrip("/")


def kokoro_health_url() -> str:
    base = kokoro_api_url().rsplit("/v1/", 1)[0]
    return f"{base}/v1/models"


def resolve_voice(lang: str, voice: str | None = None) -> str:
    if voice:
        return voice
    if lang == "pt":
        return os.getenv("KOKORO_VOICE_PT", DEFAULT_VOICES["pt"])
    if lang == "en":
        return os.getenv("KOKORO_VOICE_EN", DEFAULT_VOICES["en"])
    return DEFAULT_VOICES.get(lang, DEFAULT_VOICES["en"])


def resolve_lang_code(lang: str, voice: str) -> str:
    explicit = os.getenv("KOKORO_LANG_CODE", "").strip()
    if explicit:
        return explicit
    if voice and len(voice) >= 2 and voice[1] == "_":
        return voice[0]
    return LANG_CODES.get(lang, "a")


def is_kokoro_available(timeout: float = 2.0) -> bool:
    try:
        response = requests.get(kokoro_health_url(), timeout=timeout)
        return response.status_code == 200
    except requests.RequestException:
        return False


def _write_wav(path: Path, audio, sample_rate: int = KOKORO_SAMPLE_RATE) -> None:
    import numpy as np
    import soundfile as sf

    path.parent.mkdir(parents=True, exist_ok=True)
    samples = np.asarray(audio, dtype=np.float32)
    sf.write(str(path), samples, sample_rate)


def _wav_to_mp3(wav_path: Path, mp3_path: Path) -> None:
    from autovideo_engine.modules.audio_utils import get_ffmpeg

    ffmpeg = get_ffmpeg()
    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(wav_path),
            "-codec:a",
            "libmp3lame",
            "-q:a",
            "2",
            str(mp3_path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise KokoroTTSError(f"Conversão WAV→MP3 falhou:\n{result.stderr[-400:]}")
    wav_path.unlink(missing_ok=True)


def _synthesize_via_http(
    text: str,
    output_path: Path,
    *,
    voice: str,
    lang_code: str,
    speed: float,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "model": os.getenv("KOKORO_MODEL", "kokoro"),
        "input": text,
        "voice": voice,
        "response_format": "mp3",
        "speed": speed,
        "stream": False,
        "lang_code": lang_code,
    }
    try:
        response = requests.post(kokoro_api_url(), json=payload, timeout=600)
    except requests.RequestException as exc:
        raise KokoroTTSError(
            f"Kokoro API indisponível em {kokoro_api_url()}. "
            "Rode: ./scripts/start_kokoro.sh"
        ) from exc

    if response.status_code != 200:
        raise KokoroTTSError(
            f"Kokoro API {response.status_code}: {response.text[:300]}"
        )

    output_path.write_bytes(response.content)
    if output_path.stat().st_size < 512:
        raise KokoroTTSError(f"Áudio Kokoro inválido: {output_path}")
    return output_path


def _synthesize_via_library(
    text: str,
    output_path: Path,
    *,
    voice: str,
    lang_code: str,
) -> Path:
    try:
        from kokoro import KPipeline
    except ImportError as exc:
        raise KokoroTTSError(
            "Pacote kokoro não instalado (requer Python 3.10+). "
            "Use Kokoro-FastAPI: ./scripts/start_kokoro.sh"
        ) from exc

    wav_path = output_path.with_suffix(".wav")
    pipeline = KPipeline(lang_code=lang_code)
    chunks: list = []
    for _gs, _ps, audio in pipeline(text, voice=voice):
        chunks.append(audio)

    if not chunks:
        raise KokoroTTSError("Kokoro não retornou áudio.")

    import numpy as np

    merged = np.concatenate([np.asarray(c, dtype=np.float32) for c in chunks])
    _write_wav(wav_path, merged)
    if output_path.suffix.lower() == ".mp3":
        _wav_to_mp3(wav_path, output_path)
    else:
        wav_path.replace(output_path)
    return output_path


def synthesize_kokoro(
    text: str,
    output_path: Path,
    *,
    lang: str = "en",
    voice: str | None = None,
    speed: float | None = None,
) -> Path:
    """Gera áudio MP3 a partir de texto."""
    cleaned = prepare_script_for_tts(text) if "\n" in text else text.strip()
    if not cleaned:
        raise KokoroTTSError("Texto vazio para Kokoro TTS.")

    voice_id = resolve_voice(lang, voice)
    lang_code = resolve_lang_code(lang, voice_id)
    rate = speed if speed is not None else float(os.getenv("KOKORO_SPEED", "1.0"))

    if is_kokoro_available():
        logger.debug("Kokoro HTTP: voz=%s lang=%s", voice_id, lang_code)
        return _synthesize_via_http(
            cleaned, output_path, voice=voice_id, lang_code=lang_code, speed=rate
        )

    logger.info("Kokoro API offline — tentando biblioteca pip...")
    return _synthesize_via_library(
        cleaned, output_path, voice=voice_id, lang_code=lang_code
    )


def generate_stock_narration(
    stock: StockScript,
    output_path: Path,
    *,
    lang: str = "en",
    voice: str | None = None,
    speed: float | None = None,
    cache_dir: Path | None = None,
) -> Path:
    """Gera narração cena a cena com tts_rate e pause_after por beat."""
    scenes = stock.narrated_scenes()
    if not scenes:
        raise KokoroTTSError("Roteiro JSON sem cenas narradas.")

    voice_id = resolve_voice(lang, voice)
    base_speed = speed if speed is not None else float(os.getenv("KOKORO_SPEED", "1.0"))
    word_count = sum(len(s.narration.split()) for s in scenes)
    logger.info(
        "Kokoro TTS: gerando narração por cena (%d cenas, %d palavras, voz %s)...",
        len(scenes),
        word_count,
        voice_id,
    )
    work_dir = (cache_dir or output_path.parent) / f"tts_scenes_{stock.episode_id}"
    work_dir.mkdir(parents=True, exist_ok=True)

    segments: list[TimedAudioSegment] = []
    for scene in scenes:
        scene_path = work_dir / f"scene_{scene.id:03d}.mp3"
        scene_speed = parse_tts_rate(scene.tts_rate, default=base_speed)
        logger.debug(
            "Cena %d (%s): speed=%.2f pause=%dms",
            scene.id,
            scene.purpose or "?",
            scene_speed,
            scene.pause_after_ms,
        )
        synthesize_kokoro(
            scene.narration.strip(),
            scene_path,
            lang=lang,
            voice=voice_id,
            speed=scene_speed,
        )
        segments.append(
            TimedAudioSegment(
                path=scene_path,
                pause_after_sec=scene.pause_after_ms / 1000.0,
            )
        )

    result = (
        concat_timed_segments(segments, output_path)
        if len(segments) > 1 or segments[0].pause_after_sec > 0
        else segments[0].path
    )
    if result != output_path:
        shutil.copy2(result, output_path)

    logger.info(
        "Narração Kokoro salva: %s (%.1f KB, %d cenas)",
        output_path,
        output_path.stat().st_size / 1024,
        len(segments),
    )
    return output_path


def generate_narration(
    script_path: Path,
    output_path: Path,
    *,
    lang: str = "en",
    voice: str | None = None,
    speed: float | None = None,
) -> Path:
    """Gera MP3 de narração a partir de roteiro .txt ou .json (pipeline stock)."""
    if is_stock_script(script_path):
        stock = load_stock_script(script_path)
        return generate_stock_narration(
            stock,
            output_path,
            lang=lang,
            voice=voice,
            speed=speed,
            cache_dir=output_path.parent,
        )

    script_text = resolve_narration_text(script_path)
    word_count = len(script_text.split())
    voice_id = resolve_voice(lang, voice)
    logger.info(
        "Kokoro TTS: gerando narração (%d palavras, voz %s, lang=%s)...",
        word_count,
        voice_id,
        lang,
    )
    try:
        synthesize_kokoro(
            script_text,
            output_path,
            lang=lang,
            voice=voice_id,
            speed=speed,
        )
    except KokoroTTSError:
        raise
    except Exception as exc:
        raise KokoroTTSError(f"Falha no Kokoro TTS: {exc}") from exc

    logger.info(
        "Narração Kokoro salva: %s (%.1f KB)",
        output_path,
        output_path.stat().st_size / 1024,
    )
    return output_path


def narration_cache_path(cache_dir: Path, script_path: Path) -> Path:
    return cache_dir / f"kokoro_{script_path.stem}.mp3"
