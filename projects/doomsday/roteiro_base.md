# Doomsday Files — Roteiro Base

## Identidade narrativa

Não somos um canal de curiosidade. Somos um **sistema de simulação de desastres impossíveis**.

Cada vídeo é um arquivo classificado:

```
DOOMSDAY FILE #002
Status: Planet Earth
Simulation Ready
Running...
```

Depois, o narrador entra — voz calma, documental, como se estivesse lendo um relatório de crise.

## Fórmula de abertura (Ep. 002+)

**Tela (intro visual — futuro):**
- THE DOOMSDAY FILES
- DOOMSDAY FILE #NNN
- Status: [Subject]
- Simulation Ready → Running...

**Narração (COLD_OPEN — primeira fala):**
> At exactly [TIME]… something impossible happened.  
> [Subject]… stopped.

Pausas curtas. Frases curtas. Silêncio é ferramenta.

## Estrutura por cena (JSON)

Cada beat = 1 objeto em `scenes[]`:

```json
{
  "id": 2,
  "purpose": "COLD_OPEN",
  "timestamp": "00:08",
  "duration_sec": 22,
  "retention_score": 10,
  "emotion": "Shock",
  "camera": "Earth from space, slow zoom",
  "narration": "At exactly 8:17 AM... something impossible happened. Earth... stopped.",
  "pexels_keywords": ["earth from space", "planet earth dark", "space view earth"],
  "transition": "fade",
  "music": "cinematic suspense",
  "sfx": ["deep boom", "low drone"]
}
```

## Tom de voz

- Presente narrativo ("Right now, every person on Earth is moving...")
- Segunda pessoa ocasional ("you don't stop moving")
- Números concretos (1,000 km/h, not "very fast")
- Contraste calma → caos

## Referências de estilo

| Canal | O que pegar |
|-------|-------------|
| Kurzgesagt | Clareza científica no final |
| What If | Escala absurda, consequências em cadeia |
| Ridddle | Ritmo, tensão, música |
| RealLifeLore | Tom documental, geopolítica/escala humana |

## Checklist antes de entregar JSON

- [ ] ~1.000 palavras de narração
- [ ] 12 beats com `purpose` correto
- [ ] `retention_score` em cada cena narrada
- [ ] `pexels_keywords` únicas por cena (mín. 3)
- [ ] `series.doomsday_file` preenchido
- [ ] CTA menciona "The Doomsday Files" + próximo cenário
