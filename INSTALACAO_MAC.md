# Instalação no Mac corporativo (sem sudo)

## O que deu errado

```bash
sudo brew install ffmpeg imagemagick   # ❌ ERRADO
```

1. **`sudo brew` nunca deve ser usado** — o Homebrew foi feito para rodar sem root.
2. Seu usuário (`gustavoandrade`) **não está no sudoers** — normal em Mac de empresa.
3. O Homebrew já existe em `/opt/homebrew`, mas pertence ao admin (`ifitservices`).

---

## Caminho A — Só com seu usuário (recomendado para começar)

Você **não precisa de admin** para rodar o projeto. O pacote `imageio-ffmpeg` (já no `requirements.txt`) baixa o FFmpeg dentro do `.venv`.

### Passo a passo

```bash
cd ~/Documents/estudos/repos/videos_automaticos

# 1. Setup automático (venv + pip + .env)
chmod +x scripts/*.sh
./scripts/setup.sh

# 2. Editar chaves de API
open -e .env
# Preencha PEXELS_API_KEY (obrigatório)
# LLM padrão: Ollama (grátis) — veja seção Ollama abaixo

# 3. Instalar e configurar Ollama (LLM grátis)
# Baixe em https://ollama.com e instale o app
# Depois no terminal:
ollama pull llama3.2

# 4. Validar instalação
./scripts/verify.sh

# 5. Ativar o ambiente (sempre que abrir um terminal novo)
source .venv/bin/activate

# 6. Teste rápido com preview (60s, 720p)
python -m autovideo_engine.main \
  --preview \
  --audio ./seu_audio.mp3 \
  --script ./seu_roteiro.txt
```

### Onde pegar as chaves

| Serviço | Obrigatório? | Custo |
|---------|--------------|-------|
| `PEXELS_API_KEY` | Sim | Grátis — https://www.pexels.com/api/ |
| **Ollama** (LLM local) | Sim (padrão) | Grátis — https://ollama.com |
| `OPENAI_API_KEY` | Só se `LLM_PROVIDER=openai` | Pay-per-use |

---

## Ollama — LLM grátis (recomendado)

O projeto usa **Ollama por padrão** para gerar keywords do roteiro. Não precisa pagar OpenAI.

### Instalação

1. Baixe o app em **https://ollama.com** e instale (não precisa de admin)
2. Abra o app Ollama (fica rodando em segundo plano)
3. No terminal:

```bash
ollama pull llama3.2
```

### Modelos recomendados

| Modelo | Tamanho | Quando usar |
|--------|---------|-------------|
| `llama3.2` | ~2 GB | **Padrão** — bom equilíbrio |
| `llama3.2:1b` | ~1 GB | Mac mais lento / preview rápido |
| `qwen2.5:7b` | ~4 GB | Melhor qualidade de keywords |

Para trocar, edite no `.env`:
```
OLLAMA_MODEL=llama3.2
```

### Verificar se está funcionando

```bash
ollama list          # modelos instalados
curl http://localhost:11434/api/tags   # API respondendo
./scripts/verify.sh  # checagem completa
```

---

## Caminho B — Admin instala FFmpeg/ImageMagick (opcional, melhora performance)

Peça ao admin para abrir o Terminal **logado como admin** (não use `sudo`):

```bash
# Opção 1: trocar de usuário no terminal
su - ifitservices
# (digite a senha do admin)

# Opção 2: ou faça logout e login com o usuário admin

# Depois rode (SEM sudo):
bash ~/Documents/estudos/repos/videos_automaticos/scripts/admin_install.sh

# Opcional — fonte das legendas:
brew install --cask font-bebas-neue
```

Volte ao seu usuário e rode `./scripts/verify.sh` de novo.

---

## Comandos úteis no dia a dia

```bash
# Sempre ative o venv primeiro
cd ~/Documents/estudos/repos/videos_automaticos
source .venv/bin/activate

# Preview rápido (60s, 720p)
python -m autovideo_engine.main --preview --audio audio.mp3 --script roteiro.txt

# Render final 1080p
python -m autovideo_engine.main --audio audio.mp3 --script roteiro.txt

# Re-renderizar só composição (com cache)
python -m autovideo_engine.main --preview --audio audio.mp3 --script roteiro.txt \
  --skip-analysis --skip-download --skip-subtitles
```

---

## Problemas comuns

### `gustavoandrade is not in the sudoers file`
Normal. **Não use sudo.** Siga o Caminho A.

### `brew install` → Permission denied em `/opt/homebrew`
O Homebrew é do admin. Use o Caminho A (venv) ou peça ao admin o Caminho B.

### `ModuleNotFoundError: No module named 'dotenv'`
```bash
source .venv/bin/activate
pip install -r requirements.txt
```

### Legendas sem Bebas Neue
Funciona com fallback (Impact/Arial). Para instalar a fonte, o admin roda:
`brew install --cask font-bebas-neue`

### Whisper lento no primeiro run
No preview, o modelo `tiny` é usado automaticamente. No render final, defina no `.env`:
```
WHISPER_MODEL=base
```

### Ollama não está rodando
Abra o app Ollama (ícone na barra de menu) e rode:
```bash
ollama pull llama3.2
```

### Keywords ruins com Ollama
Tente um modelo maior: `ollama pull qwen2.5:7b` e no `.env`: `OLLAMA_MODEL=qwen2.5:7b`
