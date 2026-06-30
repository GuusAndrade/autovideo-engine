# Autovideo-Engine

Pipeline Python modular para criar documentários faceless no YouTube a partir de um áudio (ElevenLabs) e um roteiro.

## Requisitos de sistema

### macOS
```bash
brew install ffmpeg imagemagick
```

### Ubuntu/Debian
```bash
sudo apt update
sudo apt install -y ffmpeg imagemagick fonts-bebas-neue
```

### Fonte Bebas Neue (opcional, recomendado)
```bash
# macOS
brew tap homebrew/cask-fonts
brew install --cask font-bebas-neue
```

## Instalação

```bash
cd videos_automaticos
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edite .env com PEXELS_API_KEY (Ollama é o LLM padrão, grátis)
```

Obtenha a chave gratuita do Pexels em: https://www.pexels.com/api/

## Interface web (MVP)

```bash
source .venv/bin/activate
pip install -r requirements.txt
./scripts/launch_ui.sh
```

Abre em **http://127.0.0.1:7860** — escolha o modo (Stock / Atlas / Eternal), TTS Kokoro/Edge/Gemini, uploads e log em tempo real.

## Kokoro TTS (narração gratuita, local)

```bash
# 1. Subir servidor TTS (Docker — uma vez por sessão)
./scripts/start_kokoro.sh

# 2. Gerar vídeo com Kokoro
python -m autovideo_engine.main \
  --channel stock --lang en \
  --tts kokoro \
  --script roteiro.txt \
  --preview
```

Vozes padrão: `am_michael` (EN), `pm_alex` (PT). Configure em `.env`:
`KOKORO_VOICE_EN`, `KOKORO_VOICE_PT`, `TTS_PROVIDER=kokoro`

## Uso

```bash
python -m autovideo_engine.main \
  --audio ./meu_audio.mp3 \
  --script ./meu_roteiro.txt \
  --output ./output/documentario.mp4
```

### Modo preview rápido (720p)

Ideal para validar sincronização, legendas e clipes antes do render final:

```bash
python -m autovideo_engine.main \
  --audio ./meu_audio.mp3 \
  --script ./meu_roteiro.txt \
  --preview
```

O preview aplica automaticamente:

| Ajuste | Preview | Final |
|--------|---------|-------|
| Resolução | 1280×720 | 1920×1080 |
| FPS | 20 | 24 |
| Preset FFmpeg | ultrafast | medium |
| Whisper | tiny | base |
| Duração | 60s (padrão) | completa |
| Saída | `output/preview.mp4` | `output/documentary.mp4` |

Renderizar o vídeo completo em 720p (sem cortar duração):

```bash
python -m autovideo_engine.main \
  --audio ./meu_audio.mp3 \
  --script ./meu_roteiro.txt \
  --preview \
  --preview-duration 0
```

Re-renderizar só a composição preview (etapas anteriores em cache):

```bash
python -m autovideo_engine.main \
  --audio ./meu_audio.mp3 \
  --script ./meu_roteiro.txt \
  --preview \
  --skip-analysis --skip-download --skip-subtitles
```

### Reutilizar cache (re-renderização rápida)

```bash
python -m autovideo_engine.main \
  --audio ./meu_audio.mp3 \
  --script ./meu_roteiro.txt \
  --skip-analysis \
  --skip-download \
  --skip-subtitles
```

## Arquitetura

```
autovideo_engine/
├── config.py                  # Variáveis de ambiente e parâmetros globais
├── main.py                    # Orquestrador CLI
└── modules/
    ├── script_analyzer.py     # Etapa 1 — LLM + segmentação do roteiro
    ├── pexels_downloader.py   # Etapa 2 — API Pexels + fallback
    ├── subtitle_generator.py  # Etapa 3 — faster-whisper + timestamps
    └── video_composer.py      # Etapa 4 — MoviePy + Ken Burns + legendas
```

## Fluxo do pipeline

```
roteiro.txt ──► [LLM] ──► analysis.json (blocos + keywords)
                              │
                              ▼
                         [Pexels API] ──► temp_clips/*.mp4
                              │
audio.mp3 ──► [Whisper] ──► subtitles.json / subtitles.srt
                              │
                              ▼
                    [MoviePy Composer] ──► documentary.mp4
```

## Saídas geradas

| Arquivo | Descrição |
|---------|-----------|
| `cache/analysis.json` | Blocos do roteiro com keywords |
| `cache/subtitles.json` | Legendas com timestamps |
| `cache/subtitles.srt` | Legenda em formato SRT |
| `temp_clips/block_NNN.mp4` | Clipes baixados do Pexels |
| `output/documentary.mp4` | Vídeo final renderizado |

## Variáveis de ambiente

| Variável | Obrigatória | Padrão | Descrição |
|----------|-------------|--------|-----------|
| `PEXELS_API_KEY` | Sim | — | Chave da API Pexels |
| `LLM_PROVIDER` | Não | `ollama` | `ollama` (grátis) ou `openai` |
| `OLLAMA_MODEL` | Não | `llama3.2` | Modelo Ollama local |
| `OLLAMA_BASE_URL` | Não | `http://localhost:11434` | URL da API Ollama |
| `OPENAI_API_KEY` | Só com `openai` | — | Chave OpenAI (opcional) |
| `OPENAI_MODEL` | Não | `gpt-4o-mini` | Modelo OpenAI |
| `WHISPER_MODEL` | Não | `base` | Modelo Whisper (`tiny`, `base`, `small`...) |
| `WHISPER_DEVICE` | Não | `cpu` | `cpu` ou `cuda` |
| `WHISPER_COMPUTE_TYPE` | Não | `int8` | Tipo de computação do faster-whisper |

## Dicas de performance

- Use `WHISPER_MODEL=tiny` para transcrição mais rápida (menor qualidade).
- Com GPU NVIDIA: `WHISPER_DEVICE=cuda` e `WHISPER_COMPUTE_TYPE=float16`.
- Re-runs de composição: use flags `--skip-*` para pular etapas já concluídas.
- Meta de < 10 min depende do tamanho do roteiro e hardware disponível.
