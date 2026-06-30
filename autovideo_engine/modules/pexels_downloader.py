"""
Etapa 2 — Download automatizado de vídeos via Pexels Videos Search API.

Busca clipes em 1080p (16:9), trata rate limits e aplica fallback de termos.
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from autovideo_engine.config import Config
from autovideo_engine.modules.clip_selector import min_bytes_for_clip, score_pexels_video
from autovideo_engine.modules.script_analyzer import ScriptAnalysis, ScriptBlock

logger = logging.getLogger(__name__)

PEXELS_SEARCH_URL = "https://api.pexels.com/videos/search"


class PexelsAPIError(Exception):
    """Erro na comunicação com a API do Pexels."""


@dataclass
class DownloadedClip:
    """Metadados de um clipe baixado."""

    block_id: int
    file_path: Path
    keyword_used: str
    duration_sec: float | None = None
    width: int | None = None
    height: int | None = None
    secondary_path: Path | None = None
    secondary_keyword: str | None = None


class PexelsDownloader:
    """Consome a API do Pexels e baixa clipes para cada bloco do roteiro."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.session = requests.Session()
        self.session.headers.update({"Authorization": config.pexels_api_key})
        self._used_video_ids: set[int] = set()

    def download_all(self, analysis: ScriptAnalysis) -> list[DownloadedClip]:
        """Baixa um vídeo por bloco do roteiro."""
        self._used_video_ids.clear()
        self.config.temp_clips_dir.mkdir(parents=True, exist_ok=True)
        blocks = analysis.blocks
        workers = max(1, self.config.pexels_parallel_workers)

        if workers == 1:
            clips = [self._download_for_block(b) for b in blocks]
        else:
            logger.info("Download paralelo com %d workers.", workers)
            clips_map: dict[int, DownloadedClip] = {}
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {pool.submit(self._download_for_block, b): b for b in blocks}
                for future in as_completed(futures):
                    clip = future.result()
                    clips_map[clip.block_id] = clip
            clips = [clips_map[b.id] for b in blocks]

        logger.info("Download concluído: %d clipes.", len(clips))
        return clips

    def _download_for_block(self, block: ScriptBlock) -> DownloadedClip:
        search_terms = self._build_search_fallbacks(block.keywords)
        last_error: Exception | None = None
        dest = self.config.temp_clips_dir / f"block_{block.id:03d}.mp4"

        for term in search_terms:
            try:
                candidates = self._rank_videos(term, block=block)
                if not candidates:
                    raise ValueError(f"Nenhum candidato válido para '{term}'")

                for video_url, duration, width, height, video_id in candidates:
                    try:
                        self._download_file(video_url, dest)
                        self._validate_download(dest, duration)
                    except ValueError as exc:
                        logger.warning(
                            "Bloco %d — clipe rejeitado (id=%s): %s",
                            block.id,
                            video_id,
                            exc,
                        )
                        self._used_video_ids.add(video_id)
                        continue

                    self._used_video_ids.add(video_id)
                    logger.info(
                        "Bloco %d: baixado com '%s' (%dx%d, id=%s, score ok)",
                        block.id,
                        term,
                        width,
                        height,
                        video_id,
                    )
                    time.sleep(self.config.pexels_rate_limit_delay)

                    secondary_path: Path | None = None
                    secondary_keyword: str | None = None
                    want_dual = self._want_dual_clips(block)
                    if want_dual:
                        secondary_path, secondary_keyword = self._download_secondary(
                            block, primary_term=term
                        )

                    return DownloadedClip(
                        block_id=block.id,
                        file_path=dest,
                        keyword_used=term,
                        duration_sec=duration,
                        width=width,
                        height=height,
                        secondary_path=secondary_path,
                        secondary_keyword=secondary_keyword,
                    )
            except (PexelsAPIError, requests.RequestException, ValueError) as exc:
                last_error = exc
                logger.warning("Bloco %d — falha com '%s': %s", block.id, term, exc)
                time.sleep(self.config.pexels_rate_limit_delay)

        raise RuntimeError(
            f"Não foi possível baixar vídeo para o bloco {block.id}. "
            f"Último erro: {last_error}"
        )

    def _validate_download(self, dest: Path, duration_sec: float | None) -> None:
        min_bytes = min_bytes_for_clip(duration_sec, self.config.pexels_min_clip_kbps)
        size = dest.stat().st_size
        if size < min_bytes:
            dest.unlink(missing_ok=True)
            raise ValueError(
                f"bitrate baixo ({size // 1024}KB, mínimo ~{min_bytes // 1024}KB)"
            )

    def _download_secondary(
        self, block: ScriptBlock, primary_term: str
    ) -> tuple[Path | None, str | None]:
        """Baixa clipe B (cutaway) com keyword alternativa."""
        alt_terms: list[str] = []
        if len(block.keywords) > 1:
            alt_terms.append(block.keywords[1])
        if len(block.keywords) > 2:
            alt_terms.append(block.keywords[2])
        for kw in block.keywords:
            if kw != primary_term:
                alt_terms.append(kw)
        alt_terms.extend(["aerial city night", "storm clouds sky", "empty street dark"])
        alt_terms = [t for t in dict.fromkeys(alt_terms) if t != primary_term]

        dest_b = self.config.temp_clips_dir / f"block_{block.id:03d}_b.mp4"
        for term in alt_terms:
            try:
                candidates = self._rank_videos(term, skip_offset=1)
                for video_url, duration, width, height, video_id in candidates:
                    try:
                        self._download_file(video_url, dest_b)
                        self._validate_download(dest_b, duration)
                    except ValueError:
                        self._used_video_ids.add(video_id)
                        continue
                    self._used_video_ids.add(video_id)
                    logger.info(
                        "Bloco %d: cutaway B com '%s' (%dx%d)",
                        block.id,
                        term,
                        width,
                        height,
                    )
                    time.sleep(self.config.pexels_rate_limit_delay)
                    return dest_b, term
            except (PexelsAPIError, requests.RequestException, ValueError) as exc:
                logger.debug("Bloco %d cutaway '%s' falhou: %s", block.id, term, exc)
                time.sleep(self.config.pexels_rate_limit_delay * 0.5)
        return None, None

    def _build_search_fallbacks(self, keywords: list[str]) -> list[str]:
        """Gera lista de termos do mais específico ao mais genérico."""
        terms: list[str] = []
        for kw in keywords:
            terms.append(kw)
            # Versão simplificada: primeira palavra
            parts = kw.split()
            if len(parts) > 1:
                terms.append(parts[0])
        terms.extend(["cinematic nature", "documentary footage", "city aerial"])
        return list(dict.fromkeys(terms))

    def _want_dual_clips(self, block: ScriptBlock) -> bool:
        density = (block.broll_density or "").lower()
        if density == "high":
            return True
        if density == "low":
            return False
        return self.config.dual_clips_enabled

    def _min_width_for_block(self, block: ScriptBlock | None) -> int:
        if block is None:
            return 1280
        priority = (block.visual_priority or "").upper()
        if priority == "HIGH":
            return 1920
        if priority == "LOW":
            return 1280
        return 1280

    def _rank_videos(
        self,
        query: str,
        skip_offset: int = 0,
        *,
        allow_duplicates: bool = False,
        block: ScriptBlock | None = None,
    ) -> list[tuple[str, float | None, int, int, int]]:
        """Ranqueia todos os resultados da busca — melhor score primeiro."""
        min_width = self._min_width_for_block(block)
        per_page = self.config.pexels_per_page
        if block and (block.visual_priority or "").upper() == "HIGH":
            per_page = max(per_page, 25)
        params = {
            "query": query,
            "per_page": per_page,
            "orientation": "landscape",
            "size": "large",
        }

        response = self._request_with_retry(params)
        videos = response.json().get("videos", [])
        if not videos:
            raise ValueError(f"Nenhum vídeo encontrado para '{query}'")

        dedupe = self.config.pexels_deduplicate and not allow_duplicates
        ranked: list[tuple[float, str, float | None, int, int, int]] = []
        for video in videos:
            video_id = int(video.get("id") or 0)
            if dedupe and video_id in self._used_video_ids:
                continue
            file_info = self._select_best_file(video.get("video_files", []))
            if not file_info:
                continue
            width = file_info.get("width") or 0
            height = file_info.get("height") or 0
            if width < min_width:
                continue
            score = score_pexels_video(video, file_info)
            if block and (block.visual_priority or "").upper() == "HIGH":
                score += 1.0
            ranked.append(
                (
                    score,
                    file_info["link"],
                    video.get("duration"),
                    width,
                    height,
                    video_id,
                )
            )

        if not ranked and self.config.pexels_deduplicate and not allow_duplicates:
            logger.debug("'%s': relaxando deduplicação (todos já usados).", query)
            return self._rank_videos(
                query, skip_offset=skip_offset, allow_duplicates=True, block=block
            )

        if not ranked and min_width > 1280:
            logger.debug("'%s': relaxando min_width %d→1280.", query, min_width)
            relaxed_block = block
            if block is not None:
                relaxed_block = ScriptBlock(
                    id=block.id,
                    text=block.text,
                    estimated_duration_sec=block.estimated_duration_sec,
                    keywords=block.keywords,
                    visual_priority="MEDIUM",
                )
            return self._rank_videos(
                query, skip_offset=skip_offset, allow_duplicates=allow_duplicates, block=relaxed_block
            )

        ranked.sort(key=lambda item: item[0], reverse=True)
        if skip_offset:
            ranked = ranked[skip_offset:]
        return [
            (url, duration, width, height, video_id)
            for _, url, duration, width, height, video_id in ranked
        ]

    def _search_and_pick(
        self, query: str, video_index: int = 0
    ) -> tuple[str, float | None, int, int]:
        """Compatibilidade — retorna o melhor candidato da busca."""
        ranked = self._rank_videos(query, skip_offset=video_index)
        if not ranked:
            raise ValueError(f"Nenhum arquivo HD encontrado para '{query}' (idx={video_index})")
        url, duration, width, height, _ = ranked[0]
        return url, duration, width, height

    def _request_with_retry(
        self, params: dict[str, Any], max_retries: int = 3
    ) -> requests.Response:
        for attempt in range(max_retries):
            try:
                response = self.session.get(
                    PEXELS_SEARCH_URL, params=params, timeout=30
                )
            except requests.RequestException as exc:
                if attempt == max_retries - 1:
                    raise PexelsAPIError(f"Falha de rede: {exc}") from exc
                time.sleep(2 ** attempt)
                continue

            if response.status_code == 429:
                retry_after = int(response.headers.get("Retry-After", 5))
                logger.warning("Rate limit Pexels — aguardando %ds", retry_after)
                time.sleep(retry_after)
                continue

            if response.status_code >= 500:
                time.sleep(2 ** attempt)
                continue

            if not response.ok:
                raise PexelsAPIError(
                    f"Pexels retornou {response.status_code}: {response.text[:200]}"
                )

            return response

        raise PexelsAPIError("Excedido número máximo de tentativas na API Pexels.")

    def _select_best_file(self, video_files: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Seleciona o maior arquivo 16:9 disponível (prefere 4K → downscale depois)."""
        min_w = self.config.pexels_min_width
        min_h = self.config.pexels_min_height
        candidates: list[dict[str, Any]] = []

        for vf in video_files:
            width = vf.get("width") or 0
            height = vf.get("height") or 0
            if width < min_w or height < min_h:
                continue
            ratio = width / height if height else 0
            if 1.65 <= ratio <= 1.85:
                candidates.append(vf)

        if not candidates:
            for vf in video_files:
                width = vf.get("width") or 0
                height = vf.get("height") or 0
                if width >= min_w and height >= min_h:
                    candidates.append(vf)

        if not candidates:
            return None

        if self.config.pexels_prefer_4k:
            uhd = [v for v in candidates if (v.get("width") or 0) >= 3840]
            if uhd:
                candidates = uhd

        return max(candidates, key=lambda v: (v.get("width", 0) * v.get("height", 0)))

    @staticmethod
    def _download_file(url: str, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with requests.get(url, stream=True, timeout=120) as response:
            response.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)

        if dest.stat().st_size < 1024:
            dest.unlink(missing_ok=True)
            raise ValueError(f"Download corrompido ou vazio: {dest}")
