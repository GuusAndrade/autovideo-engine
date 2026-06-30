"""TTS via Gemini API — vozes expressivas para narração Atlas."""

from __future__ import annotations

import logging
import subprocess
import time
import wave
from pathlib import Path

import imageio_ffmpeg

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "gemini-2.5-flash-preview-tts"
DEFAULT_RETRY_WAIT_SEC = 40.0
MAX_RETRIES = 8

STYLE_PROMPTS = {
    "pt": (
        "Leia em português brasileiro como um jovem narrando uma história de "
        "mistério e ficção científica. Tom íntimo, tenso e cinematográfico. "
        "Use pausas naturais entre frases. Não adicione comentários extras, "
        "apenas leia o texto:\n\n"
    ),
    "en": (
        "Read in English as a young man narrating a mystery sci-fi story. "
        "Intimate, tense, cinematic tone. Natural pauses. Read only the text:\n\n"
    ),
}


def _write_pcm_wav(path: Path, pcm: bytes, *, rate: int = 24000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm)


def _wav_to_mp3(wav_path: Path, mp3_path: Path) -> Path:
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(wav_path),
            "-codec:a",
            "libmp3lame",
            "-qscale:a",
            "2",
            str(mp3_path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg WAV→MP3 falhou: {result.stderr[-500:]}")
    return mp3_path


def _extract_pcm_from_response(response) -> bytes:
    if not response.candidates:
        raise RuntimeError("Gemini TTS não retornou candidatos")
    content = response.candidates[0].content
    if not content or not content.parts:
        raise RuntimeError("Gemini TTS não retornou partes de áudio")

    for part in content.parts:
        inline = getattr(part, "inline_data", None)
        if inline and inline.data:
            data = inline.data
            if isinstance(data, str):
                import base64

                return base64.b64decode(data)
            return bytes(data)
    raise RuntimeError("Gemini TTS não retornou áudio inline")


def synthesize_gemini_tts(
    text: str,
    output: Path,
    *,
    api_key: str,
    voice: str,
    lang: str = "pt",
    model: str = DEFAULT_MODEL,
    style_prompt: str | None = None,
) -> Path:
    """Gera MP3 a partir de texto usando Gemini TTS."""
    if not api_key:
        raise ValueError("GEMINI_API_KEY ausente")

    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise RuntimeError("Instale google-genai: pip install google-genai") from exc

    prefix = style_prompt or STYLE_PROMPTS.get(lang, STYLE_PROMPTS["en"])
    input_text = f"{prefix}{text.strip()}"
    language_code = "pt-BR" if lang == "pt" else "en-US"

    client = genai.Client(api_key=api_key)
    logger.debug("Gemini TTS: model=%s voice=%s (%d chars)", model, voice, len(text))

    last_error: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = client.models.generate_content(
                model=model,
                contents=input_text,
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(
                        language_code=language_code,
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                voice_name=voice,
                            )
                        ),
                    ),
                ),
            )
            break
        except Exception as exc:
            last_error = exc
            err = str(exc)
            if "429" in err or "RESOURCE_EXHAUSTED" in err:
                wait = DEFAULT_RETRY_WAIT_SEC
                logger.warning(
                    "Gemini rate limit (tentativa %d/%d) — aguardando %.0fs...",
                    attempt,
                    MAX_RETRIES,
                    wait,
                )
                time.sleep(wait)
                continue
            raise
    else:
        raise RuntimeError(f"Gemini TTS esgotou tentativas: {last_error}") from last_error

    pcm = _extract_pcm_from_response(response)
    wav_path = output.with_suffix(".wav")
    _write_pcm_wav(wav_path, pcm)
    _wav_to_mp3(wav_path, output)
    if wav_path.exists():
        wav_path.unlink()
    return output
