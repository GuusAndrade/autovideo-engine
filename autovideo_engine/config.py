"""Configuração central do Autovideo-Engine."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass
class Config:
    """Parâmetros globais do pipeline."""

    pexels_api_key: str = field(default_factory=lambda: os.getenv("PEXELS_API_KEY", ""))

    # LLM — padrão: Ollama (grátis, local). Alternativa: openai
    llm_provider: str = field(
        default_factory=lambda: os.getenv("LLM_PROVIDER", "ollama").lower()
    )
    ollama_base_url: str = field(
        default_factory=lambda: os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    )
    ollama_model: str = field(
        default_factory=lambda: os.getenv("OLLAMA_MODEL", "llama3.2")
    )
    ollama_timeout_sec: int = field(
        default_factory=lambda: int(os.getenv("OLLAMA_TIMEOUT_SEC", "180"))
    )
    ollama_batch_size: int = field(
        default_factory=lambda: int(os.getenv("OLLAMA_BATCH_SIZE", "6"))
    )

    # OpenAI (opcional — só se LLM_PROVIDER=openai)
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    openai_model: str = field(default_factory=lambda: os.getenv("OPENAI_MODEL", "gpt-4o-mini"))

    whisper_model: str = field(default_factory=lambda: os.getenv("WHISPER_MODEL", "base"))
    whisper_device: str = field(default_factory=lambda: os.getenv("WHISPER_DEVICE", "cpu"))
    whisper_compute_type: str = field(
        default_factory=lambda: os.getenv("WHISPER_COMPUTE_TYPE", "int8")
    )

    # Diretórios de trabalho
    temp_clips_dir: Path = field(default_factory=lambda: Path("./temp_clips"))
    output_dir: Path = field(default_factory=lambda: Path("./output"))
    cache_dir: Path = field(default_factory=lambda: Path("./cache"))

    # Parâmetros de roteiro
    min_block_duration: float = field(
        default_factory=lambda: float(os.getenv("MIN_BLOCK_DURATION", "5.0"))
    )
    max_block_duration: float = field(
        default_factory=lambda: float(os.getenv("MAX_BLOCK_DURATION", "10.0"))
    )
    words_per_second: float = 2.5  # ritmo médio de narração documental

    # Parâmetros de vídeo
    target_width: int = 1920
    target_height: int = 1080
    target_fps: int = 24
    render_preset: str = "medium"
    ken_burns_zoom: float = 0.12
    ken_burns_enabled: bool = True
    vignette_enabled: bool = False
    crossfade_enabled: bool = False
    crossfade_duration: float = field(
        default_factory=lambda: float(os.getenv("CROSSFADE_DURATION", "0.4"))
    )
    video_crf: int = field(
        default_factory=lambda: int(os.getenv("VIDEO_CRF", "23"))
    )
    sharpen_enabled: bool = field(
        default_factory=lambda: os.getenv("SHARPEN_ENABLED", "0") == "1"
    )
    low_memory_render: bool = field(
        default_factory=lambda: os.getenv("LOW_MEMORY_RENDER", "1") != "0"
    )

    # Preview rápido (720p, render acelerado)
    preview_mode: bool = False
    preview_max_duration_sec: float | None = None

    # Resolução mínima aceita no download Pexels (prefere 4K quando disponível)
    pexels_min_width: int = 1920
    pexels_min_height: int = 1080
    pexels_prefer_4k: bool = field(
        default_factory=lambda: os.getenv("PEXELS_PREFER_4K", "1") != "0"
    )

    # Legendas
    subtitle_font: str = "Bebas-Neue"
    subtitle_font_fallbacks: tuple[str, ...] = ("Impact", "Arial-Bold", "Helvetica-Bold")
    subtitle_fontsize: int = field(
        default_factory=lambda: int(os.getenv("SUBTITLE_FONTSIZE", "40"))
    )
    subtitle_margin_v: int = field(
        default_factory=lambda: int(os.getenv("SUBTITLE_MARGIN_V", "140"))
    )
    subtitle_color: str = "yellow"
    subtitle_stroke_color: str = "black"
    subtitle_stroke_width: int = 3

    # Pexels
    pexels_rate_limit_delay: float = field(
        default_factory=lambda: float(os.getenv("PEXELS_RATE_LIMIT_DELAY", "0.6"))
    )
    pexels_parallel_workers: int = field(
        default_factory=lambda: int(os.getenv("PEXELS_PARALLEL_WORKERS", "1"))
    )
    pexels_per_page: int = 5
    pexels_deduplicate: bool = field(
        default_factory=lambda: os.getenv("PEXELS_DEDUPLICATE", "1") != "0"
    )
    pexels_min_clip_kbps: int = field(
        default_factory=lambda: int(os.getenv("PEXELS_MIN_CLIP_KBPS", "2500"))
    )

    # Trilha de fundo
    background_music_dir: Path = field(default_factory=lambda: Path("./background_music"))
    background_music_subdir: str | None = None
    background_music_tags: list[str] | None = None
    background_music_enabled: bool = field(
        default_factory=lambda: os.getenv("BACKGROUND_MUSIC_ENABLED", "1") != "0"
    )
    background_music_volume: float = field(
        default_factory=lambda: float(os.getenv("BACKGROUND_MUSIC_VOLUME", "0.15"))
    )
    background_music_override: Path | None = None
    auto_fetch_background_music: bool = field(
        default_factory=lambda: os.getenv("AUTO_FETCH_BACKGROUND_MUSIC", "1") != "0"
    )
    jamendo_client_id: str = field(
        default_factory=lambda: os.getenv("JAMENDO_CLIENT_ID", "")
    )

    # TTS — narração automática (Edge TTS grátis)
    tts_provider: str = field(
        default_factory=lambda: os.getenv("TTS_PROVIDER", "").lower()
    )
    edge_voice: str = field(
        default_factory=lambda: os.getenv("EDGE_TTS_VOICE", "en-US-EricNeural")
    )
    edge_rate: str = field(
        default_factory=lambda: os.getenv("EDGE_TTS_RATE", "+0%")
    )
    edge_pitch: str = field(
        default_factory=lambda: os.getenv("EDGE_TTS_PITCH", "+0Hz")
    )
    edge_volume: str = field(
        default_factory=lambda: os.getenv("EDGE_TTS_VOLUME", "+0%")
    )

    # Gemini TTS — vozes expressivas (canal Atlas)
    gemini_api_key: str = field(
        default_factory=lambda: os.getenv("GEMINI_API_KEY", "")
    )
    gemini_tts_model: str = field(
        default_factory=lambda: os.getenv("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts")
    )
    gemini_tts_voice_pt: str = field(
        default_factory=lambda: os.getenv("GEMINI_TTS_VOICE_PT", "Achird")
    )
    gemini_tts_voice_en: str = field(
        default_factory=lambda: os.getenv("GEMINI_TTS_VOICE_EN", "Charon")
    )

    # Kokoro TTS — local, gratuito (via Kokoro-FastAPI ou pip em Python 3.10+)
    kokoro_voice_pt: str = field(
        default_factory=lambda: os.getenv("KOKORO_VOICE_PT", "pm_alex")
    )
    kokoro_voice_en: str = field(
        default_factory=lambda: os.getenv("KOKORO_VOICE_EN", "am_michael")
    )
    kokoro_speed: float = field(
        default_factory=lambda: float(os.getenv("KOKORO_SPEED", "1.0"))
    )

    # Multi-canal
    channel_id: str = "stock"
    pipeline: str = "stock"
    lang: str = field(
        default_factory=lambda: os.getenv("VIDEO_LANG", "pt").lower()
    )
    episode_assets_dir: Path | None = None
    dialogue_pause_sec: float = field(
        default_factory=lambda: float(os.getenv("DIALOGUE_PAUSE_SEC", "0.4"))
    )

    # HyperFrames — motion HTML/GSAP (canal eternal)
    hyperframes_enabled: bool = field(
        default_factory=lambda: os.getenv("HYPERFRAMES_ENABLED", "0") == "1"
    )
    hyperframes_placeholder: bool = field(
        default_factory=lambda: os.getenv("HYPERFRAMES_PLACEHOLDER", "1") != "0"
    )
    hyperframes_quality: str = field(
        default_factory=lambda: os.getenv("HYPERFRAMES_QUALITY", "standard")
    )
    hyperframes_workers: int = field(
        default_factory=lambda: int(os.getenv("HYPERFRAMES_WORKERS", "1"))
    )
    hyperframes_low_memory: bool = field(
        default_factory=lambda: os.getenv("HYPERFRAMES_LOW_MEMORY", "1") != "0"
    )

    # Transições entre clipes (segundos)
    clip_fade_duration: float = field(
        default_factory=lambda: float(os.getenv("CLIP_FADE_DURATION", "0.5"))
    )

    # Edição dinâmica avançada
    dual_clips_enabled: bool = False
    keyword_pop_enabled: bool = False
    keyword_pop_duration: float = field(
        default_factory=lambda: float(os.getenv("KEYWORD_POP_DURATION", "2.0"))
    )
    color_grade_enabled: bool = False
    color_grade_preset: str = field(
        default_factory=lambda: os.getenv("COLOR_GRADE_PRESET", "documentary_dark")
    )
    film_grain_enabled: bool = False
    scanlines_enabled: bool = False
    assets_dir: Path = field(default_factory=lambda: Path("./assets"))

    # Editly — transições GL (Node.js)
    editly_enabled: bool = field(
        default_factory=lambda: os.getenv("EDITLY_ENABLED", "0") == "1"
    )
    editly_transition_duration: float = field(
        default_factory=lambda: float(os.getenv("EDITLY_TRANSITION_DURATION", "0.5"))
    )
    editly_transitions: tuple[str, ...] = (
        "fade",
        "fadegrayscale",
        "directional-left",
        "directional-right",
        "simplezoom",
    )
    editly_fast: bool = False

    def apply_fast(self) -> None:
        """
        Modo rápido para render final — alvo ~15–25 min em vez de horas.

        - Blocos maiores (12–18s) → ~30–45 clipes em vez de 300+
        - Downloads Pexels em paralelo
        - Whisper tiny, preset veryfast, sem Ken Burns
        """
        self.min_block_duration = 12.0
        self.max_block_duration = 18.0
        self.pexels_rate_limit_delay = 0.35
        self.pexels_parallel_workers = 3
        self.render_preset = "veryfast"
        self.ken_burns_enabled = False
        self.low_memory_render = True
        if os.getenv("WHISPER_MODEL") is None:
            self.whisper_model = "tiny"

    def apply_quality(self) -> None:
        """Encode e downscale de maior nitidez para YouTube."""
        self.video_crf = 18
        self.sharpen_enabled = True
        self.pexels_prefer_4k = True
        self.pexels_per_page = 15
        self.color_grade_enabled = True
        self.color_grade_preset = "documentary_dark"
        if self.render_preset in ("ultrafast", "veryfast"):
            self.render_preset = "fast"

    @property
    def target_block_duration(self) -> float:
        """Ponto ideal de corte — meio do intervalo min/max."""
        return (self.min_block_duration + self.max_block_duration) / 2.0

    def apply_pro(self) -> None:
        """Edição profissional conservadora — sem efeitos que tremem ou parecem amadores."""
        self.min_block_duration = 10.0
        self.max_block_duration = 14.0
        self.crossfade_duration = 0.5
        self.clip_fade_duration = 0.0
        self.color_grade_enabled = True
        self.color_grade_preset = "documentary_dark"
        self.pexels_deduplicate = True
        self.pexels_min_clip_kbps = 2500
        self.pexels_per_page = max(self.pexels_per_page, 15)
        self.editly_enabled = True
        self.crossfade_enabled = False
        # Desligado de propósito — causam tremor visual ou look amador
        self.ken_burns_enabled = False
        self.vignette_enabled = False
        self.dual_clips_enabled = False
        self.keyword_pop_enabled = False
        self.film_grain_enabled = False
        self.scanlines_enabled = False

    def apply_dynamic(self) -> None:
        """Alias legado — redireciona para apply_pro."""
        self.apply_pro()

    def apply_preview(self, max_duration_sec: float | None = 60.0) -> None:
        """
        Ativa modo preview para iteração rápida.

        - 720p em vez de 1080p
        - FPS reduzido e preset ultrafast no FFmpeg
        - Whisper tiny (transcrição mais rápida)
        - Download Pexels aceita 720p
        - Opcionalmente limita duração renderizada (padrão: 60s)
        """
        self.preview_mode = True
        self.preview_max_duration_sec = max_duration_sec if max_duration_sec else None

        self.target_width = 1280
        self.target_height = 720
        self.target_fps = 20
        self.render_preset = "ultrafast"
        self.subtitle_fontsize = 34
        # ~14% da altura 720p — equivalente a 140px em 1080p (safe zone YouTube)
        self.subtitle_margin_v = 93
        self.ken_burns_zoom = 0.08
        self.editly_fast = True

        self.pexels_min_width = 1280
        self.pexels_min_height = 720

        if os.getenv("WHISPER_MODEL") is None:
            self.whisper_model = "tiny"

    def validate(self) -> None:
        """Valida chaves obrigatórias e cria diretórios."""
        missing = []
        if self.pipeline == "stock" and not self.pexels_api_key:
            missing.append("PEXELS_API_KEY")

        if self.llm_provider == "openai" and not self.openai_api_key:
            missing.append("OPENAI_API_KEY (necessária com LLM_PROVIDER=openai)")

        if self.llm_provider not in ("ollama", "openai"):
            raise EnvironmentError(
                f"LLM_PROVIDER inválido: '{self.llm_provider}'. Use 'ollama' ou 'openai'."
            )

        if missing:
            raise EnvironmentError(
                f"Variáveis de ambiente obrigatórias ausentes: {', '.join(missing)}. "
                "Copie .env.example para .env e preencha as chaves."
            )

        for directory in (
            self.temp_clips_dir,
            self.output_dir,
            self.cache_dir,
            self.background_music_dir,
            self.assets_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)
