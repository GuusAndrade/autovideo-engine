# Atlas — YouTube Channel Setup

Checklist para configurar o canal antes do primeiro upload.

---

## Branding

| Campo | Valor sugerido |
|-------|----------------|
| **Channel name** | Atlas |
| **Handle** | `@AtlasNarrativas` (ou `@AtlasSciFi` se ocupado) |
| **Tagline** | E se fosse você? |
| **Language** | Português (Brasil) |
| **Category** | Entretenimento |

### Channel description (copiar)

```
E se você acordasse e descobrisse que não havia mais ninguém na Terra?

Atlas é uma série de narrativas sci-fi em primeira pessoa — mistério, suspense e perguntas "e se?" que prendem do início ao cliffhanger.

Novos episódios em breve.

🔔 Inscreva-se para não perder o próximo capítulo.

#SciFi #Mistério #Narrativa #FicçãoCientífica
```

### Channel keywords (Settings → Advanced)

```
atlas, ficção científica, mistério, suspense, narrativa, sci-fi br,
terra vazia, e se, história em primeira pessoa, cliffhanger,
projeto êxodo, cidade abandonada, vídeo narrado
```

### Banner (2560×1440)

- Fundo: cidade noturna azul/cinza (mesmo visual dos vídeos)
- Texto: **ATLAS**
- Subtexto: *E se fosse você?*
- Personagem Atlas à esquerda (hoodie com "A")
- Safe zone central: 1546×423 px — texto principal aqui

### Profile picture (800×800)

- Close do sprite `neutral` ou `scared` do Atlas
- Fundo escuro azulado
- Legível em 48×48 px (mobile)

---

## Primeiro upload

| Item | Arquivo / valor |
|------|-----------------|
| Vídeo | `output/atlas/quando_acordei_ep1.mp4` |
| Thumbnail | `assets/atlas/youtube/thumbs/quando_acordei_ep1.jpg` |
| Publish kit | `assets/atlas/youtube/quando_acordei_PUBLISH.md` |
| Título | Quando Eu Acordei, Não Havia Mais Ninguém na Terra |

---

## Playlist sugerida

**Atlas — Temporada 1**

1. Ep. 1 — Quando Eu Acordei, Não Havia Mais Ninguém na Terra
2. Ep. 2 — *(em produção)*

---

## End screen & cards

- **End screen (últimos 20s):** botão Inscrever-se + vídeo sugerido (Ep. 2 quando existir)
- **Card aos 0:30:** Inscrever-se
- **Pinned comment:** pergunta para engajamento — *"O que você faria se acordasse sozinho na Terra?"*

---

## Links úteis

- Assets: `assets/atlas/`
- Roteiro Ep. 1: `input/scripts/atlas/quando_acordei.pt.json`
- Pipeline: `python -m autovideo_engine.main --channel atlas --lang pt`
