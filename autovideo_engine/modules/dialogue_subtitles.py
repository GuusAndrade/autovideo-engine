"""Legendas a partir do roteiro de diálogo (timestamps do TTS)."""

from __future__ import annotations

import re

from autovideo_engine.modules.dialogue_parser import TimedDialogueLine
from autovideo_engine.modules.subtitle_generator import SubtitleCue, SubtitleTrack

SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+")


def _split_text_chunks(text: str, max_words: int = 10) -> list[str]:
    """Quebra monólogos longos em legendas curtas (2–3 linhas na tela)."""
    text = text.strip()
    if not text:
        return []

    chunks: list[str] = []
    for sentence in SENTENCE_SPLIT.split(text):
        sentence = sentence.strip()
        if not sentence:
            continue
        words = sentence.split()
        if len(words) <= max_words:
            chunks.append(sentence)
            continue
        # Frase longa: quebra em grupos de palavras (tenta respeitar vírgulas)
        clauses = re.split(r"(?<=[,;:])\s+", sentence)
        buffer: list[str] = []
        buffer_words = 0

        def flush() -> None:
            nonlocal buffer, buffer_words
            if buffer:
                chunks.append(" ".join(buffer))
                buffer = []
                buffer_words = 0

        for clause in clauses:
            clause_words = clause.split()
            if buffer_words + len(clause_words) <= max_words:
                buffer.extend(clause_words)
                buffer_words += len(clause_words)
            else:
                flush()
                for i in range(0, len(clause_words), max_words):
                    group = clause_words[i : i + max_words]
                    if len(group) <= max_words:
                        chunks.append(" ".join(group))
        flush()

    return chunks


def subtitles_from_dialogue(
    timed_lines: list[TimedDialogueLine],
    lang: str,
    *,
    include_speaker: bool = False,
    max_words_per_cue: int = 10,
) -> SubtitleTrack:
    cues: list[SubtitleCue] = []
    for line in timed_lines:
        chunks = _split_text_chunks(line.text, max_words_per_cue)
        if not chunks:
            continue

        line_start = max(0.0, line.start)
        line_end = max(line_start + 0.05, line.end)
        duration = line_end - line_start
        total_words = sum(len(chunk.split()) for chunk in chunks)
        t = line_start

        for i, chunk in enumerate(chunks):
            text = chunk
            if include_speaker and i == 0:
                text = f"{line.speaker}: {text}"

            if i == len(chunks) - 1:
                end = line_end
            else:
                word_count = len(chunk.split())
                seg = duration * (word_count / total_words) if total_words else duration
                end = min(line_end, t + max(0.8, seg))

            cues.append(SubtitleCue(start=t, end=end, text=text))
            t = end

    return SubtitleTrack(cues=cues, language=lang)
