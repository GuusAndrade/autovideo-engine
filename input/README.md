# Coloque seus arquivos de entrada aqui

## `audio/`
Áudios do ElevenLabs (MP3 ou WAV).

Exemplo com **dois áudios** (parte 1 + parte 2):
```
input/audio/parte1.mp3
input/audio/parte2.mp3
```

## `scripts/`
Roteiro completo em um único `.txt` (texto das duas partes juntas).

```
input/scripts/roteiro.txt
```

## Comando com 2 áudios

```bash
python -m autovideo_engine.main \
  --preview \
  --audio ./input/audio/parte1.mp3 ./input/audio/parte2.mp3 \
  --script ./input/scripts/roteiro.txt
```

O pipeline junta os áudios automaticamente na ordem informada.
