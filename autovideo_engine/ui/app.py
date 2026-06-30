"""Interface web MVP — Autovideo Engine (FastAPI)."""

from __future__ import annotations

import shutil
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from autovideo_engine.runner import PIPELINE_MODES, PipelineRequest, channels_for_mode, run_pipeline

REPO_ROOT = Path(__file__).resolve().parents[2]
UPLOAD_ROOT = REPO_ROOT / "cache" / "ui_uploads"


@dataclass
class JobState:
    status: str = "queued"  # queued | running | done | error
    log: str = ""
    output_path: str | None = None
    error: str | None = None
    elapsed_sec: float = 0.0


_jobs: dict[str, JobState] = {}
_jobs_lock = threading.Lock()


def _save_upload(upload: Optional[UploadFile], dest_dir: Path, name: str) -> Optional[Path]:
    if upload is None or not upload.filename:
        return None
    dest_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(upload.filename).suffix.lower() or ""
    dest = dest_dir / f"{name}{suffix}"
    with dest.open("wb") as handle:
        shutil.copyfileobj(upload.file, handle)
    return dest


def _run_job(job_id: str, request: PipelineRequest) -> None:
    with _jobs_lock:
        _jobs[job_id].status = "running"
    result = run_pipeline(request)
    with _jobs_lock:
        state = _jobs[job_id]
        state.log = result.log
        state.elapsed_sec = result.elapsed_sec
        if result.success:
            state.status = "done"
            state.output_path = str(result.output_path) if result.output_path else None
        else:
            state.status = "error"
            state.error = result.error


HTML_PAGE = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Autovideo Engine</title>
  <style>
    :root { --bg:#0f1419; --card:#1a2332; --border:#2d3a4f; --text:#e8eef7; --muted:#8b9cb3;
            --accent:#3b82f6; --accent-h:#2563eb; --ok:#22c55e; --err:#ef4444; }
    * { box-sizing: border-box; }
    body { font-family: system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text);
           margin: 0; padding: 2rem 1rem; line-height: 1.5; }
    .wrap { max-width: 880px; margin: 0 auto; }
    h1 { font-size: 1.75rem; margin: 0 0 .25rem; }
    .sub { color: var(--muted); margin-bottom: 1.5rem; }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px;
            padding: 1.25rem 1.5rem; margin-bottom: 1rem; }
    label { display: block; font-size: .85rem; font-weight: 600; margin-bottom: .35rem; }
    .field { margin-bottom: 1rem; }
    select, input[type=text], input[type=number] {
      width: 100%; padding: .55rem .7rem; border-radius: 8px; border: 1px solid var(--border);
      background: var(--bg); color: var(--text); font-size: .95rem;
    }
    input[type=file] { font-size: .9rem; color: var(--muted); }
    .row { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 1rem; }
    @media (max-width: 700px) { .row { grid-template-columns: 1fr; } }
    .modes { display: grid; gap: .5rem; }
    .mode-opt { display: flex; align-items: flex-start; gap: .5rem; padding: .6rem .75rem;
                border: 1px solid var(--border); border-radius: 8px; cursor: pointer; }
    .mode-opt:has(input:checked) { border-color: var(--accent); background: #1e2a3d; }
    .mode-opt small { display: block; color: var(--muted); font-weight: 400; }
    .checks { display: flex; flex-wrap: wrap; gap: 1rem; font-size: .9rem; }
    .checks label { font-weight: 400; display: flex; align-items: center; gap: .35rem; margin: 0; }
    button {
      width: 100%; padding: .85rem; font-size: 1rem; font-weight: 600; border: none; border-radius: 10px;
      background: var(--accent); color: #fff; cursor: pointer; margin-top: .5rem;
    }
    button:hover { background: var(--accent-h); }
    button:disabled { opacity: .55; cursor: not-allowed; }
    #status { font-weight: 600; }
    #status.ok { color: var(--ok); }
    #status.err { color: var(--err); }
    pre#log {
      background: #0a0e14; border: 1px solid var(--border); border-radius: 8px; padding: 1rem;
      font-size: .78rem; max-height: 320px; overflow: auto; white-space: pre-wrap; margin: 0;
    }
    video { width: 100%; border-radius: 8px; margin-top: .75rem; background: #000; }
    details { font-size: .9rem; color: var(--muted); }
    #eternal-assets { display: none; }
  </style>
</head>
<body>
<div class="wrap">
  <h1>Autovideo Engine</h1>
  <p class="sub">Crie vídeos sem linha de comando — Stock (Pexels), Atlas ou Eternal.</p>

  <form id="form" class="card" enctype="multipart/form-data">
    <div class="field modes">
      <label>Modo de produção</label>
      <label class="mode-opt"><input type="radio" name="mode" value="stock" checked />
        <span><strong>Stock</strong> — banco de vídeos (Pexels)<small>DoomsDay Files · roteiro .txt</small></span></label>
      <label class="mode-opt"><input type="radio" name="mode" value="atlas" />
        <span><strong>Atlas</strong> — narrativa animada<small>Universo Atlas · roteiro .json</small></span></label>
      <label class="mode-opt"><input type="radio" name="mode" value="eternal" />
        <span><strong>Eternal</strong> — diálogo com imagens<small>Encontros Eternos · roteiro .json</small></span></label>
    </div>

    <div class="row">
      <div class="field">
        <label for="channel">Canal</label>
        <select name="channel" id="channel"></select>
      </div>
      <div class="field">
        <label for="lang">Idioma</label>
        <select name="lang" id="lang">
          <option value="en">English</option>
          <option value="pt">Português</option>
        </select>
      </div>
      <div class="field">
        <label for="quality_mode">Qualidade</label>
        <select name="quality_mode" id="quality_mode">
          <option value="preview">Preview — rápido (~60s)</option>
          <option value="final">Final — YouTube</option>
          <option value="fast">Fast — stock acelerado</option>
        </select>
      </div>
    </div>

    <div class="row">
      <div class="field">
        <label for="script">Roteiro *</label>
        <input type="file" name="script" id="script" accept=".txt,.json" required />
      </div>
      <div class="field">
        <label for="audio">Narração (MP3/WAV)</label>
        <input type="file" name="audio" id="audio" accept="audio/*" />
      </div>
      <div class="field">
        <label for="music">Música de fundo</label>
        <input type="file" name="music" id="music" accept="audio/*" />
      </div>
    </div>

    <div class="field" id="eternal-assets">
      <label for="assets_path">Pasta de assets (Eternal)</label>
      <input type="text" name="assets_path" id="assets_path" placeholder="./assets/episodes/meu_episodio" />
    </div>

    <div class="field">
      <label for="tts">Narração automática (TTS)</label>
      <select name="tts" id="tts">
        <option value="">Usar narração enviada</option>
        <option value="kokoro">Kokoro TTS — local, gratuito</option>
        <option value="edge">Edge TTS</option>
        <option value="gemini">Gemini TTS (Atlas)</option>
      </select>
    </div>

    <details class="field">
      <summary>Opções avançadas</summary>
      <div class="checks" style="margin-top:.75rem">
        <label><input type="checkbox" name="no_music" /> Sem música</label>
        <label><input type="checkbox" name="skip_tts" /> Cache narração</label>
        <label><input type="checkbox" name="skip_analysis" /> Cache análise</label>
        <label><input type="checkbox" name="skip_download" /> Cache Pexels</label>
        <label><input type="checkbox" name="skip_subtitles" /> Cache legendas</label>
      </div>
      <div class="field" style="margin-top:.75rem">
        <label for="preview_duration">Duração máx. preview (seg, 0=completo)</label>
        <input type="number" name="preview_duration" id="preview_duration" value="60" min="0" max="600" />
      </div>
    </details>

    <button type="submit" id="submit">Gerar vídeo</button>
  </form>

  <div class="card">
    <div id="status">Aguardando…</div>
    <pre id="log"></pre>
    <video id="player" controls style="display:none"></video>
  </div>

  <p class="sub" style="font-size:.85rem;margin-top:1rem">
    <strong>Kokoro TTS:</strong> rode <code>./scripts/start_kokoro.sh</code> antes de gerar (Docker).
    DoomsDay → Stock + EN + Kokoro. Atlas → JSON + PT + Kokoro ou Gemini.
  </p>
</div>

<script>
const CHANNELS = __CHANNELS_JSON__;
const form = document.getElementById('form');
const channelSel = document.getElementById('channel');
const statusEl = document.getElementById('status');
const logEl = document.getElementById('log');
const player = document.getElementById('player');
const eternalAssets = document.getElementById('eternal-assets');
let pollTimer = null;

function channelsForMode(mode) {
  const allowed = CHANNELS[mode] || [];
  channelSel.innerHTML = '';
  allowed.forEach(c => {
    const o = document.createElement('option');
    o.value = c; o.textContent = c;
    channelSel.appendChild(o);
  });
}

document.querySelectorAll('input[name=mode]').forEach(r => {
  r.addEventListener('change', () => {
    channelsForMode(r.value);
    eternalAssets.style.display = r.value === 'eternal' ? 'block' : 'none';
    if (r.value === 'atlas') document.getElementById('lang').value = 'pt';
    if (r.value === 'stock') document.getElementById('lang').value = 'en';
  });
});
channelsForMode('stock');

function boolVal(name) {
  const el = form.elements[name];
  return el && el.checked;
}

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  clearInterval(pollTimer);
  player.style.display = 'none';
  statusEl.className = '';
  statusEl.textContent = 'Enviando arquivos…';
  logEl.textContent = '';
  document.getElementById('submit').disabled = true;

  const fd = new FormData(form);
  fd.set('no_music', boolVal('no_music'));
  fd.set('skip_tts', boolVal('skip_tts'));
  fd.set('skip_analysis', boolVal('skip_analysis'));
  fd.set('skip_download', boolVal('skip_download'));
  fd.set('skip_subtitles', boolVal('skip_subtitles'));

  try {
    const res = await fetch('/api/jobs', { method: 'POST', body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Falha ao iniciar');
    pollJob(data.job_id);
  } catch (err) {
    statusEl.className = 'err';
    statusEl.textContent = '❌ ' + err.message;
    document.getElementById('submit').disabled = false;
  }
});

function pollJob(id) {
  pollTimer = setInterval(async () => {
    const res = await fetch('/api/jobs/' + id);
    const data = await res.json();
    logEl.textContent = data.log || '';
    if (data.status === 'running' || data.status === 'queued') {
      statusEl.textContent = '⏳ Renderizando… (pode levar vários minutos)';
      return;
    }
    clearInterval(pollTimer);
    document.getElementById('submit').disabled = false;
    if (data.status === 'done') {
      statusEl.className = 'ok';
      statusEl.textContent = '✅ Pronto em ' + (data.elapsed_sec / 60).toFixed(1) + ' min';
      if (data.video_url) {
        player.src = data.video_url;
        player.style.display = 'block';
      }
    } else {
      statusEl.className = 'err';
      statusEl.textContent = '❌ ' + (data.error || 'Erro desconhecido');
    }
  }, 2000);
}
</script>
</body>
</html>
"""


def create_app() -> FastAPI:
    app = FastAPI(title="Autovideo Engine", version="0.1.0")
    channels_json = {
        mode: channels_for_mode(mode) for mode in PIPELINE_MODES
    }

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return HTML_PAGE.replace("__CHANNELS_JSON__", str(channels_json).replace("'", '"'))

    @app.post("/api/jobs")
    async def create_job(
        mode: str = Form(...),
        channel: str = Form(...),
        lang: str = Form("en"),
        quality_mode: str = Form("preview"),
        tts: str = Form(""),
        assets_path: str = Form(""),
        no_music: str = Form("false"),
        skip_tts: str = Form("false"),
        skip_analysis: str = Form("false"),
        skip_download: str = Form("false"),
        skip_subtitles: str = Form("false"),
        preview_duration: float = Form(60.0),
        script: UploadFile = File(...),
        audio: Optional[UploadFile] = File(None),
        music: Optional[UploadFile] = File(None),
    ) -> JSONResponse:
        if mode not in PIPELINE_MODES:
            return JSONResponse({"detail": f"Modo inválido: {mode}"}, status_code=400)

        info = PIPELINE_MODES[mode]
        job_id = uuid.uuid4().hex[:10]
        job_dir = UPLOAD_ROOT / job_id

        script_path = _save_upload(script, job_dir, "script")
        audio_path = _save_upload(audio, job_dir, "narration")
        music_path = _save_upload(music, job_dir, "music_upload")

        if not script_path:
            return JSONResponse({"detail": "Roteiro obrigatório"}, status_code=400)

        use_edge = tts == "edge"
        if info["needs_audio_or_tts"] and not audio_path and tts not in ("edge", "kokoro"):
            return JSONResponse(
                {"detail": "Stock: envie narração ou escolha Kokoro/Edge TTS"},
                status_code=400,
            )

        assets_dir = Path(assets_path).expanduser() if assets_path.strip() else None
        if mode == "eternal" and assets_dir and not assets_dir.exists():
            return JSONResponse(
                {"detail": f"Pasta não encontrada: {assets_dir}"},
                status_code=400,
            )

        def _flag(v: str) -> bool:
            return v.lower() in ("true", "1", "on", "yes")

        request = PipelineRequest(
            mode=mode,
            channel=channel,
            script_path=script_path,
            lang=lang,
            audio_path=audio_path,
            music_path=music_path,
            assets_dir=assets_dir,
            preview=quality_mode == "preview",
            preview_duration=preview_duration,
            quality=quality_mode == "final",
            fast=quality_mode == "fast",
            no_music=_flag(no_music),
            tts_provider=tts,
            skip_tts=_flag(skip_tts),
            skip_analysis=_flag(skip_analysis),
            skip_download=_flag(skip_download),
            skip_subtitles=_flag(skip_subtitles),
            job_dir=job_dir,
        )

        with _jobs_lock:
            _jobs[job_id] = JobState()

        thread = threading.Thread(target=_run_job, args=(job_id, request), daemon=True)
        thread.start()
        return JSONResponse({"job_id": job_id})

    @app.get("/api/jobs/{job_id}")
    def job_status(job_id: str) -> JSONResponse:
        with _jobs_lock:
            state = _jobs.get(job_id)
        if not state:
            return JSONResponse({"detail": "Job não encontrado"}, status_code=404)
        payload = {
            "status": state.status,
            "log": state.log,
            "error": state.error,
            "elapsed_sec": state.elapsed_sec,
            "video_url": f"/api/jobs/{job_id}/video" if state.output_path else None,
        }
        return JSONResponse(payload)

    @app.get("/api/jobs/{job_id}/video")
    def job_video(job_id: str) -> FileResponse:
        with _jobs_lock:
            state = _jobs.get(job_id)
        if not state or not state.output_path:
            raise HTTPException(status_code=404, detail="Vídeo indisponível")
        path = Path(state.output_path)
        if not path.exists():
            raise HTTPException(status_code=404, detail="Arquivo não encontrado")
        return FileResponse(path, media_type="video/mp4", filename=path.name)

    return app


def main() -> None:
    import uvicorn

    UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    uvicorn.run(create_app(), host="127.0.0.1", port=7860, log_level="info")


if __name__ == "__main__":
    main()
