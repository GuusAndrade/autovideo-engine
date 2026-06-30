"""
Etapa 1 — Análise do roteiro e extração de tags via LLM.

Divide o roteiro em blocos lógicos de 5–10 segundos e gera palavras-chave
cinematográficas em inglês para busca de vídeos de estoque.

Suporta Ollama (local/grátis) e OpenAI (opcional).
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from autovideo_engine.config import Config
from autovideo_engine.modules.llm_providers import get_llm_provider

logger = logging.getLogger(__name__)

SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+")
WORD_SPLIT = re.compile(r"\s+")

SYSTEM_PROMPT = (
    "You are a documentary B-roll researcher for dark, atmospheric YouTube documentaries.\n"
    "For each narration block, output exactly 3 English search phrases for Pexels video search.\n"
    "Rules:\n"
    "- Each phrase: 2–4 words describing VISIBLE scenes (not abstract ideas)\n"
    "- Match the mood of the narration (ominous, calm, industrial, cosmic, etc.)\n"
    "- Prefer what a cameraman would film (e.g. 'smoke stacks night', 'empty highway dusk')\n"
    "- Vary shot types when the text allows: wide landscape, close detail, aerial view\n"
    "- NEVER use single words. NEVER append 'cinematic' to random words.\n"
    "- Ignore markdown formatting in the text.\n"
    "Return ONLY valid JSON."
)

MARKDOWN_HEADER = re.compile(r"^#+\s*")
LAZY_KEYWORD = re.compile(r"^\w+\s+cinematic$", re.I)


@dataclass
class ScriptBlock:
    """Bloco lógico do roteiro com tags de busca."""

    id: int
    text: str
    estimated_duration_sec: float
    keywords: list[str]
    purpose: str | None = None
    retention_score: int | None = None
    emotion: str | None = None
    energy: int | None = None
    music_intensity: int | None = None
    tts_rate: str | None = None
    pause_after_ms: int = 0
    visual_priority: str | None = None
    broll_density: str | None = None
    fact_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScriptAnalysis:
    """Resultado completo da análise do roteiro."""

    blocks: list[ScriptBlock]
    total_estimated_duration_sec: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "blocks": [b.to_dict() for b in self.blocks],
            "total_estimated_duration_sec": self.total_estimated_duration_sec,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScriptAnalysis:
        blocks = [
            ScriptBlock(
                id=b["id"],
                text=b["text"],
                estimated_duration_sec=b["estimated_duration_sec"],
                keywords=b["keywords"],
                purpose=b.get("purpose"),
                retention_score=b.get("retention_score"),
                emotion=b.get("emotion"),
                energy=b.get("energy"),
                music_intensity=b.get("music_intensity"),
                tts_rate=b.get("tts_rate"),
                pause_after_ms=int(b.get("pause_after_ms") or 0),
                visual_priority=b.get("visual_priority"),
                broll_density=b.get("broll_density"),
                fact_type=b.get("fact_type"),
            )
            for b in data["blocks"]
        ]
        return cls(
            blocks=blocks,
            total_estimated_duration_sec=data["total_estimated_duration_sec"],
        )

    def trim_for_duration(self, max_duration_sec: float) -> ScriptAnalysis:
        """Retorna cópia com blocos suficientes para cobrir max_duration_sec."""
        trimmed: list[ScriptBlock] = []
        accumulated = 0.0
        for block in self.blocks:
            if accumulated >= max_duration_sec:
                break
            trimmed.append(block)
            accumulated += block.estimated_duration_sec
        if not trimmed and self.blocks:
            trimmed = [self.blocks[0]]
        total = sum(b.estimated_duration_sec for b in trimmed)
        return ScriptAnalysis(blocks=trimmed, total_estimated_duration_sec=total)


class ScriptAnalyzer:
    """Analisa roteiro, segmenta em blocos e enriquece com keywords via LLM."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.llm = get_llm_provider(config)
        logger.info("LLM provider: %s", config.llm_provider)

    def analyze(
        self, script: str, max_duration_sec: float | None = None
    ) -> ScriptAnalysis:
        """Pipeline completo: segmentação + geração de keywords."""
        script = self._clean_script(script.strip())
        if not script:
            raise ValueError("O roteiro está vazio.")

        raw_blocks = self._split_into_blocks(script)
        logger.info("Roteiro dividido em %d blocos.", len(raw_blocks))

        if max_duration_sec is not None:
            raw_blocks = self._trim_raw_blocks(raw_blocks, max_duration_sec)
            logger.info(
                "Análise limitada a %d blocos (~%.0fs).",
                len(raw_blocks),
                sum(b["estimated_duration_sec"] for b in raw_blocks),
            )

        enriched = self._generate_keywords_batch(raw_blocks)
        total = sum(b.estimated_duration_sec for b in enriched)

        return ScriptAnalysis(blocks=enriched, total_estimated_duration_sec=total)

    @staticmethod
    def _trim_raw_blocks(
        blocks: list[dict[str, Any]], max_duration_sec: float
    ) -> list[dict[str, Any]]:
        trimmed: list[dict[str, Any]] = []
        accumulated = 0.0
        for block in blocks:
            if accumulated >= max_duration_sec:
                break
            trimmed.append(block)
            accumulated += block["estimated_duration_sec"]
        return trimmed or blocks[:1]

    @staticmethod
    def _clean_script(script: str) -> str:
        """Remove markdown (# títulos) e linhas vazias."""
        lines: list[str] = []
        for line in script.split("\n"):
            cleaned = MARKDOWN_HEADER.sub("", line).strip()
            if cleaned:
                lines.append(cleaned)
        return "\n".join(lines)

    def _raw_duration(self, text: str) -> float:
        """Duração real pela contagem de palavras (sem piso artificial)."""
        word_count = len(WORD_SPLIT.split(text.strip()))
        return word_count / self.config.words_per_second

    def _estimate_duration(self, text: str) -> float:
        word_count = len(WORD_SPLIT.split(text.strip()))
        duration = word_count / self.config.words_per_second
        return max(
            self.config.min_block_duration,
            min(self.config.max_block_duration, duration),
        )

    def _split_into_blocks(self, script: str) -> list[dict[str, Any]]:
        """Divide o roteiro em blocos com ritmo natural (~target entre min e max)."""
        paragraphs = [p.strip() for p in script.split("\n") if p.strip()]
        blocks: list[dict[str, Any]] = []
        block_id = 1
        buffer = ""
        target = self.config.target_block_duration

        def flush_buffer() -> None:
            nonlocal block_id, buffer
            if not buffer.strip():
                return
            blocks.append(
                {
                    "id": block_id,
                    "text": buffer.strip(),
                    "estimated_duration_sec": self._estimate_duration(buffer),
                }
            )
            block_id += 1
            buffer = ""

        for paragraph in paragraphs:
            sentences = SENTENCE_SPLIT.split(paragraph)
            for sentence in sentences:
                sentence = sentence.strip()
                if not sentence:
                    continue

                candidate = f"{buffer} {sentence}".strip() if buffer else sentence
                est = self._raw_duration(candidate)

                if est > self.config.max_block_duration and buffer:
                    flush_buffer()
                    buffer = sentence
                elif est >= target:
                    buffer = candidate
                    flush_buffer()
                else:
                    buffer = candidate

        flush_buffer()

        if not blocks:
            raise ValueError("Não foi possível segmentar o roteiro em blocos válidos.")

        return blocks

    def _generate_keywords_batch(self, raw_blocks: list[dict[str, Any]]) -> list[ScriptBlock]:
        """Chama a LLM em lotes para gerar 3 keywords cinematográficas por bloco."""
        batch_size = (
            self.config.ollama_batch_size
            if self.config.llm_provider == "ollama"
            else len(raw_blocks)
        )
        keyword_map: dict[int, list[str]] = {}

        for i in range(0, len(raw_blocks), batch_size):
            batch = raw_blocks[i : i + batch_size]
            batch_num = i // batch_size + 1
            total_batches = (len(raw_blocks) + batch_size - 1) // batch_size
            logger.info(
                "Gerando keywords — lote %d/%d (%d blocos)...",
                batch_num,
                total_batches,
                len(batch),
            )

            parsed = self._call_llm_for_batch(batch)
            for item in parsed.get("blocks", []):
                block_id = item.get("id")
                keywords = item.get("keywords", [])
                if block_id is not None and isinstance(keywords, list):
                    keyword_map[int(block_id)] = [str(k) for k in keywords[:3]]

        return self._merge_keywords(raw_blocks, self._build_response_map(keyword_map, raw_blocks))

    def _build_response_map(
        self, keyword_map: dict[int, list[str]], raw_blocks: list[dict[str, Any]]
    ) -> dict[str, Any]:
        return {
            "blocks": [
                {"id": b["id"], "keywords": keyword_map.get(b["id"], [])}
                for b in raw_blocks
            ]
        }

    def _call_llm_for_batch(self, batch: list[dict[str, Any]]) -> dict[str, Any]:
        payload = [
            {"id": b["id"], "text": b["text"], "estimated_duration_sec": b["estimated_duration_sec"]}
            for b in batch
        ]

        user_prompt = (
            "Analyze these documentary narration blocks and return JSON:\n"
            '{"blocks": [{"id": 1, "text": "...", "estimated_duration_sec": 7.0, '
            '"keywords": ["phrase one", "phrase two", "phrase three"]}]}\n\n'
            f"Blocks:\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
        )

        try:
            return self.llm.generate_json(SYSTEM_PROMPT, user_prompt)
        except RuntimeError:
            raise
        except Exception as exc:
            logger.error("Falha na geração de keywords via LLM: %s", exc)
            raise RuntimeError(f"Erro ao gerar keywords com a LLM: {exc}") from exc

    def _merge_keywords(
        self, raw_blocks: list[dict[str, Any]], llm_response: dict[str, Any]
    ) -> list[ScriptBlock]:
        """Combina blocos originais com keywords da LLM, com fallback heurístico."""
        keyword_map: dict[int, list[str]] = {}
        for item in llm_response.get("blocks", []):
            block_id = item.get("id")
            keywords = item.get("keywords", [])
            if block_id is not None and isinstance(keywords, list):
                keyword_map[int(block_id)] = [str(k) for k in keywords[:3]]

        result: list[ScriptBlock] = []
        for raw in raw_blocks:
            bid = raw["id"]
            keywords = keyword_map.get(bid) or []
            keywords = [k for k in keywords if not LAZY_KEYWORD.match(k)]
            if len(keywords) < 3:
                keywords.extend(self._fallback_keywords(raw["text"]))
                keywords = list(dict.fromkeys(keywords))[:3]

            result.append(
                ScriptBlock(
                    id=bid,
                    text=raw["text"],
                    estimated_duration_sec=raw["estimated_duration_sec"],
                    keywords=keywords,
                )
            )

        return result

    @staticmethod
    def _fallback_keywords(text: str) -> list[str]:
        """Keywords heurísticas a partir do conteúdo do bloco."""
        text = MARKDOWN_HEADER.sub("", text).strip()
        lower = text.lower()

        themed: list[tuple[list[str], list[str]]] = [
            (["sun", "solar", "eclipse"], ["solar eclipse sky", "sun light rays", "dark sun horizon"]),
            (["sky", "blue"], ["blue sky clouds", "clear sky timelapse", "clouds moving sky"]),
            (["city", "street", "cars"], ["city street traffic", "urban aerial view", "cars highway night"]),
            (["bird", "air", "atmosphere"], ["birds flying sky", "aerial atmosphere view", "open sky landscape"]),
            (["power", "plant", "factory"], ["power plant industrial", "factory smoke stacks", "industrial complex aerial"]),
            (["airplane", "aviation"], ["airplane contrails sky", "airport runway planes", "jet flying clouds"]),
            (["cold", "ice", "winter"], ["frozen landscape winter", "ice glacier aerial", "snow storm city"]),
            (["dark", "night"], ["dark city night", "night sky stars", "moonlight landscape"]),
            (["ocean", "sea"], ["ocean waves aerial", "deep sea dark", "coastline storm"]),
        ]
        for triggers, phrases in themed:
            if any(t in lower for t in triggers):
                return phrases

        words = re.findall(r"[a-zA-Z]{4,}", lower)
        unique = list(dict.fromkeys(words))[:3]
        if unique:
            return [f"{unique[0]} nature scene", f"{unique[min(1, len(unique)-1)]} documentary", "cinematic landscape"]
        return ["cinematic landscape", "documentary footage", "atmospheric scene"]


def save_analysis(analysis: ScriptAnalysis, path: str | Path) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(analysis.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Análise salva em %s", output)


def load_analysis(path: str | Path) -> ScriptAnalysis:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return ScriptAnalysis.from_dict(data)
