# Doomsday Files — Regras de Retenção

Cada episódio de 8 minutos segue **engenharia de retenção** inspirada em Kurzgesagt, What If, Ridddle e RealLifeLore — com storytelling mais cinematográfico.

## Arco obrigatório (12 beats)

| Beat | Timestamp | `purpose` | Retenção | Função |
|------|-----------|-----------|----------|--------|
| 1 | 00:00 | `SIMULATION_BOOT` | — | UI: DOOMSDAY FILE #NNN, Status, Running... (visual; sem narração ou SFX) |
| 2 | 00:08 | `COLD_OPEN` | 10 | Gancho absurdo — 1 frase impossível |
| 3 | 00:28 | `MAIN_QUESTION` | 9 | Pergunta central do episódio |
| 4 | 00:48 | `FIRST_CONSEQUENCE` | 8 | Primeira consequência física |
| 5 | 01:28 | `ESCALATION` | 8 | Escala aumenta — números, velocidade, mortes |
| 6 | 02:08 | `PLOT_TWIST` | 10 | "But that's not even the worst part..." |
| 7 | 03:08 | `SECOND_CONSEQUENCE` | 7 | Segunda onda de destruição |
| 8 | 04:08 | `NEW_DISCOVERY` | 8 | Fato que quase ninguém sabe |
| 9 | 05:08 | `EVERYTHING_WORSENS` | 9 | Tudo piora — pico de tensão |
| 10 | 06:08 | `HOPE` | 7 | Existe esperança? Bunker, zona crepuscular, etc. |
| 11 | 07:08 | `SCIENCE_EXPLANATION` | 6 | Por que isso é (quase) impossível na vida real |
| 12 | 07:48 | `CTA` | 5 | Fechamento + inscrição no canal |

## Regras de ouro

1. **Primeiros 5 segundos** — zero contexto. Só impacto.
2. **A cada 45–60s** — novo elemento (número chocante, twist, ou escala maior).
3. **Nunca 3 parágrafos seguidos** sem mudança visual (nova keyword Pexels).
4. **`retention_score` 10** — reservado para COLD_OPEN e PLOT_TWIST.
5. **Tom** — simulação séria, não clickbait barato. "Status: Planet Earth. Running..."
6. **Meta de palavras** — ~1.000 palavras totais (~70–90 por beat narrado).
7. **Keywords** — sempre inglês, 2–4 palavras, cenas filmáveis (Pexels).

## Emoções por beat (`emotion`)

| Beat | Emoção sugerida |
|------|-----------------|
| COLD_OPEN | Shock, Curiosity |
| MAIN_QUESTION | Curiosity |
| FIRST_CONSEQUENCE | Fear |
| ESCALATION | Dread |
| PLOT_TWIST | Disbelief |
| SECOND_CONSEQUENCE | Horror |
| NEW_DISCOVERY | Awe |
| EVERYTHING_WORSENS | Despair |
| HOPE | Tension → Relief |
| SCIENCE_EXPLANATION | Wonder |
| CTA | Inspiration |

## Anti-padrões

- Não começar com "Hey guys, welcome back..."
- Não explicar física antes do gancho
- Não usar keywords abstratas ("destruction", "science")
- Não repetir a mesma keyword em beats consecutivos

## Campos de performance (JSON → pipeline)

| Campo | Uso no render |
|-------|----------------|
| `tts_rate` | Velocidade Kokoro por cena (`-8%` = mais lento/suspense) |
| `pause_after` | Silêncio em ms após a cena (ex: 700 após "Earth... stopped.") |
| `music_intensity` / `energy` | Escala volume global da trilha (1–10) |
| `visual_priority` | HIGH → Pexels 1080p+ obrigatório |
| `broll_density` | high → cutaway B-roll extra |
| `fact_type` | Editorial — marcar hipóteses como `speculation` |
