# Projeto Doomsday

**The Doomsday Files** — pipeline cinematográfico para vídeos dark automatizados.

Não é só gerar vídeos. É um **sistema**: identidade visual, narrativa, retenção, JSON, thumbnails, títulos e automação.

## Estrutura

```
projects/doomsday/
├── season_1.json          # Catálogo da temporada (ep. 001–010)
├── scripts/               # 1 JSON = 1 episódio completo
│   ├── _beat_template.json
│   └── 002_earth_stops_spinning.json
├── prompts/               # Prompts para ChatGPT gerar episódios
├── automation/            # Scripts de render
├── thumbnails/            # Thumbs por episódio
├── music/                 # Trilhas curadas do canal
├── retention_rules.md     # Engenharia de retenção (12 beats)
├── roteiro_base.md        # Tom, abertura simulation, checklist
├── thumbnail_rules.md
├── title_rules.md
└── youtube_rules.md
```

## Fluxo

```
Tema → ChatGPT (prompts/generate_episode.md) → scripts/NNN.json
     → ./automation/render_episode.sh 002
     → output/stock/doomsday_002_earth_stops_spinning.mp4
```

## Season 1

| # | Episódio | Status |
|---|----------|--------|
| 001 | The Sun Disappears | planned |
| 002 | Earth Stops Spinning | draft (v1 ~2min; v2 pendente) |
| 003 | The Moon Explodes | planned |
| 004 | Gravity Doubles | planned |
| 005 | Oxygen Disappears | planned |
| 006 | The Core Cools Down | planned |
| 007 | Black Hole Enters Solar System | planned |
| 008 | Earth Stops Orbiting the Sun | planned |
| 009 | The Oceans Evaporate | planned |
| 010 | Humans Become Immortal | planned |

## Schema JSON

- **Doomsday (completo):** `autovideo_engine/schemas/doomsday_script.schema.json`
- **Stock (base):** `autovideo_engine/schemas/stock_script.schema.json`
- **Template 12 beats:** `scripts/_beat_template.json`

## Render rápido

```bash
# Preview 60s
./projects/doomsday/automation/render_episode.sh 002 --preview

# Final YouTube
./projects/doomsday/automation/render_episode.sh 002 --quality
```

## O que o pipeline usa hoje

| Campo | Status |
|-------|--------|
| `scenes[].narration` | ✅ TTS Kokoro |
| `scenes[].pexels_keywords` | ✅ Download Pexels |
| `video.voice`, `music_style` | ✅ Config automático |
| `intro` simulation UI | 🔜 visual (só metadata por enquanto) |
| `purpose`, `retention_score` | 📝 editorial (validação futura) |
| `sfx`, `transition` por cena | 🔜 reservado |

## Próximos passos

1. Você envia **v2 do ep. 002** (~1000 palavras, 12 beats)
2. Render final 8 min
3. Gerar ep. 001 e 003 com o prompt em `prompts/`
4. Intro animada "DOOMSDAY FILE #NNN" no compositor
5. Thumbnail generator a partir de `metadata.thumbnail_text`
