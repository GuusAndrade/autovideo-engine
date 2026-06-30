"""Provedores de LLM — Ollama (local/grátis) e OpenAI (opcional)."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Protocol

import requests
from openai import OpenAI, OpenAIError

from autovideo_engine.config import Config

logger = logging.getLogger(__name__)

JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


class LLMProvider(Protocol):
    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        ...


def get_llm_provider(config: Config) -> LLMProvider:
    if config.llm_provider == "openai":
        return OpenAIProvider(config)
    return OllamaProvider(config)


def parse_llm_json(content: str) -> dict[str, Any]:
    """Extrai JSON da resposta, tolerando markdown ou texto extra."""
    content = content.strip()
    if not content:
        raise ValueError("Resposta vazia da LLM")

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass

    match = JSON_BLOCK_RE.search(content)
    if match:
        return json.loads(match.group(1))

    start, end = content.find("{"), content.rfind("}")
    if start != -1 and end > start:
        return json.loads(content[start : end + 1])

    raise ValueError(f"JSON inválido na resposta da LLM: {content[:200]}...")


class OllamaProvider:
    """LLM local via Ollama — gratuito, roda no Mac."""

    def __init__(self, config: Config) -> None:
        self.base_url = config.ollama_base_url.rstrip("/")
        self.model = config.ollama_model
        self.timeout = config.ollama_timeout_sec

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        url = f"{self.base_url}/api/chat"
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.3},
        }

        try:
            response = requests.post(url, json=payload, timeout=self.timeout)
            response.raise_for_status()
            data = response.json()
            content = data.get("message", {}).get("content", "")
            return parse_llm_json(content)
        except requests.ConnectionError as exc:
            raise RuntimeError(
                "Ollama não está rodando. Instale em https://ollama.com e execute:\n"
                f"  ollama pull {self.model}\n"
                "  ollama serve"
            ) from exc
        except requests.RequestException as exc:
            raise RuntimeError(f"Erro na API Ollama: {exc}") from exc


class OpenAIProvider:
    """OpenAI API — opcional, pay-per-use."""

    def __init__(self, config: Config) -> None:
        if not config.openai_api_key:
            raise EnvironmentError(
                "OPENAI_API_KEY é obrigatória quando LLM_PROVIDER=openai. "
                "Use LLM_PROVIDER=ollama para rodar grátis localmente."
            )
        self.client = OpenAI(api_key=config.openai_api_key)
        self.model = config.openai_model

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.4,
            )
            content = response.choices[0].message.content or "{}"
            return parse_llm_json(content)
        except (OpenAIError, ValueError) as exc:
            raise RuntimeError(f"Erro na API OpenAI: {exc}") from exc


def check_ollama_available(config: Config) -> tuple[bool, str]:
    """Verifica se o Ollama está acessível e o modelo está instalado."""
    base = config.ollama_base_url.rstrip("/")
    try:
        response = requests.get(f"{base}/api/tags", timeout=5)
        response.raise_for_status()
        models = [m.get("name", "").split(":")[0] for m in response.json().get("models", [])]
        model_base = config.ollama_model.split(":")[0]
        if model_base not in models and config.ollama_model not in [
            m.get("name", "") for m in response.json().get("models", [])
        ]:
            installed = ", ".join(models) or "nenhum"
            return False, (
                f"Modelo '{config.ollama_model}' não encontrado. "
                f"Instalados: {installed}. Rode: ollama pull {config.ollama_model}"
            )
        return True, f"Ollama OK — modelo {config.ollama_model}"
    except requests.RequestException as exc:
        return False, (
            f"Ollama inacessível em {base}. "
            f"Instale em https://ollama.com e abra o app. ({exc})"
        )
