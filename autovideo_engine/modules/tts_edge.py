"""
Narração via Microsoft Edge TTS (grátis).

Gera MP3 a partir do roteiro para alimentar o pipeline.
"""

from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)

MARKDOWN_HEADER = re.compile(r"^#+\s*")


def prepare_script_for_tts(script: str) -> str:
    """Limpa markdown e normaliza quebras para leitura natural."""
    lines: list[str] = []
    for line in script.splitlines():
        cleaned = MARKDOWN_HEADER.sub("", line).strip()
        if cleaned:
            lines.append(cleaned)
    text = "\n".join(lines).strip()
    if not text:
        raise ValueError("O roteiro está vazio após limpeza.")
    return text


def narration_cache_path(cache_dir: Path, script_path: Path) -> Path:
    return cache_dir / f"narration_{script_path.stem}.mp3"


async def _synthesize(text: str, voice: str, output_path: Path, rate: str) -> None:
    import edge_tts

    output_path.parent.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    await communicate.save(str(output_path))


def generate_narration(
    script_path: Path,
    output_path: Path,
    voice: str = "en-US-EricNeural",
    rate: str = "+0%",
) -> Path:
    """Gera MP3 de narração a partir do roteiro (.txt ou .json stock)."""
    from autovideo_engine.modules.stock_script_parser import resolve_narration_text

    script_text = resolve_narration_text(script_path)
    text = prepare_script_for_tts(script_text)
    word_count = len(text.split())
    logger.info(
        "Edge TTS: gerando narração (%d palavras, voz %s)...",
        word_count,
        voice,
    )
    try:
        asyncio.run(_synthesize(text, voice, output_path, rate))
    except ImportError as exc:
        raise RuntimeError(
            "Pacote edge-tts não instalado. Rode: pip install edge-tts"
        ) from exc
    except Exception as exc:
        raise RuntimeError(f"Falha no Edge TTS: {exc}") from exc

    if not output_path.exists() or output_path.stat().st_size < 1024:
        raise RuntimeError(f"Arquivo de narração inválido: {output_path}")

    logger.info("Narração salva: %s (%.1f KB)", output_path, output_path.stat().st_size / 1024)
    return output_path
