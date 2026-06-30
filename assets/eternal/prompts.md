# Prompts — Encontros Eternos (Leonardo / Bing Image Creator)

Estilo fixo para **consistência visual** entre episódios. Copie o bloco BASE e troque só a cena/personagem.

---

## Bloco BASE (cole no início de todo prompt)

```
cinematic oil painting, biblical scene, dramatic chiaroscuro lighting,
Caravaggio style, hyperrealistic, rich dark tones, golden divine light rays,
16:9 aspect ratio, no text, no watermark, no modern elements, masterpiece
```

---

## Personagem — close-up (5–8 por personagem)

Substitua `{PERSONAGEM}` e `{DETALHE}`:

```
{BASE}
close-up portrait of biblical {PERSONAGEM}, {DETALHE},
weathered face, expressive eyes, ancient middle eastern features,
oil on canvas texture
```

**Exemplos:**

| Personagem | DETALHE |
|------------|---------|
| King David | young warrior king, harp nearby, torn royal robe |
| Apostle Paul | bald aged man, scroll in hand, Roman chains |
| Moses | elderly prophet, radiant skin, holding stone tablets |
| Elijah | rugged prophet, wind in hair, fire reflection in eyes |

---

## Personagem — plano médio

```
{BASE}
medium shot of biblical {PERSONAGEM}, standing in ethereal golden mist,
{EMOCAO}, cinematic depth of field
```

Emoções: `contemplative`, `grieving`, `awe-struck`, `peaceful after storm`

---

## Cenário — eternidade (3–5 por episódio)

```
{BASE}
vast heavenly landscape, soft clouds, divine light from above,
no people, empty throne of light in distance, sense of eternity and peace
```

```
{BASE}
dark storm clouds parting to reveal golden light, biblical apocalyptic sky,
dramatic contrast, no text
```

---

## Negative prompt (Leonardo)

```
cartoon, anime, 3d render, modern clothing, glasses, text, watermark,
logo, blurry, low quality, oversaturated, comic book
```

---

## Organização de arquivos

Salve as imagens geradas em:

```
assets/episodes/davi_paulo_eternidade/
  davi/
    01.mp4    ← Leonardo animado (prioridade)
    01.jpg    ← fallback estático
    02.mp4
    ...
  paulo/
    01.jpg
    ...
```

**Vídeo animado (Leonardo):** salve como `01.mp4` … `10.mp4` na pasta do personagem.
Se existir `.mp4` e `.jpg` com o mesmo número, o pipeline usa o **vídeo**.
Falas longas (>8–10 s de clip): o vídeo **repete em loop** até o fim da fala.

Mínimo MVP: **3 imagens por personagem** (6 total para diálogo de 2).

O pipeline alterna as imagens a cada fala daquele personagem.

**Teste sem imagens:** com HyperFrames ativo (padrão no canal eternal), o pipeline usa **gradientes placeholder** por personagem até você colocar os `.jpg` nas pastas.

---

## HyperFrames (motion por fala)

Cada fala vira um clip GSAP (zoom lento + vinheta + grain). Instalação:

```bash
npm install --omit=optional   # só HyperFrames; Editly é opcional e exige canvas
```

Flags úteis:

| Flag | Efeito |
|------|--------|
| `--preview` | 720p + qualidade `draft` no HyperFrames |
| `--no-hyperframes` | fallback Ken Burns FFmpeg |
| `--no-placeholder` | exige imagens em cada pasta de personagem |

Cache de render: `cache/hyperframes/<episodio>/`

---

## Vozes Edge TTS (grátis)

| Personagem tipo | PT | EN |
|-----------------|----|----|
| Patriarca / profeta maduro | `pt-BR-AntonioNeural` (+ `rate_pt: "-10%"`, `pitch_pt: "-2Hz"`) | `en-US-AndrewMultilingualNeural` |
| Apóstolo / voz distinta | `pt-PT-DuarteNeural` (pt-PT, masculino) | `en-US-BrianMultilingualNeural` |
| Narrador neutro | `pt-BR-FranciscaNeural` | `en-US-GuyNeural` |

Configure no JSON do roteiro (`characters` → `voice_pt` / `voice_en`).

Ajuste fino por personagem (opcional): `rate_pt`, `rate_en`, `pitch_pt`, `pitch_en`, `volume_pt`, `volume_en`.
Ex.: Antonio menos robótico → `"rate_pt": "-10%"`, `"pitch_pt": "-2Hz"`, `"volume_pt": "-3%"`.

---

## Comando render

```bash
source .venv/bin/activate

python -m autovideo_engine.main \
  --channel eternal \
  --lang pt \
  --script ./input/scripts/eternal/davi_paulo.json \
  --assets ./assets/episodes/davi_paulo \
  --output ./output/eternal/davi_paulo_pt.mp4
```

Versão inglês (mesmas imagens):

```bash
python -m autovideo_engine.main \
  --channel eternal \
  --lang en \
  --script ./input/scripts/eternal/davi_paulo.json \
  --assets ./assets/episodes/davi_paulo \
  --skip-tts \
  --output ./output/eternal/davi_paulo_en.mp4
```

(Remova `--skip-tts` na primeira vez em EN para gerar áudio inglês.)
