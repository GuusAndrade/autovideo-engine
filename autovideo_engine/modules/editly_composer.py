"""
Compositor Editly — transições GL entre cenas.

Fluxo:
  1. FFmpeg normaliza cada bloco (scale, color grade, duração exata)
  2. Editly concatena com transições GL
  3. FFmpeg queima legendas ASS + muxa áudio
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path

from autovideo_engine.config import Config
from autovideo_engine.modules.ffmpeg_composer import FFmpegComposer, get_ffmpeg
from autovideo_engine.modules.pexels_downloader import DownloadedClip
from autovideo_engine.modules.script_analyzer import ScriptAnalysis
from autovideo_engine.modules.subtitle_generator import SubtitleCue, SubtitleTrack

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class EditlyNotFoundError(RuntimeError):
    """Editly CLI não disponível."""


def find_editly_cli() -> list[str]:
    """Resolve comando editly — local node_modules, PATH global ou npx."""
    local = PROJECT_ROOT / "node_modules" / ".bin" / "editly"
    if local.exists():
        return [str(local)]
    global_bin = shutil.which("editly")
    if global_bin:
        return [global_bin]
    npx = shutil.which("npx")
    if npx:
        return [npx, "--yes", "editly"]
    raise EditlyNotFoundError(
        "Editly não encontrado. Rode na raiz do projeto: npm install"
    )


def compensate_for_transitions(
    block_durations: dict[int, float],
    num_blocks: int,
    transition_duration: float,
) -> dict[int, float]:
    """Alonga segmentos para o vídeo final bater com o áudio após crossfades."""
    if num_blocks <= 1 or transition_duration <= 0:
        return block_durations
    overlap = transition_duration * (num_blocks - 1)
    total = sum(block_durations.values())
    if total <= 0:
        return block_durations
    factor = (total + overlap) / total
    return {block_id: dur * factor for block_id, dur in block_durations.items()}


class EditlyComposer:
    """Monta vídeo com transições GL via Editly + legendas via FFmpeg."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.ffmpeg = FFmpegComposer(config)

    def compose(
        self,
        audio_path: Path,
        analysis: ScriptAnalysis,
        clips: list[DownloadedClip],
        subtitles: SubtitleTrack,
        output_path: Path,
        render_duration: float,
        blocks: list,
        block_durations: dict[int, float],
        subtitle_cues: list[SubtitleCue],
    ) -> Path:
        segments_dir = self.config.cache_dir / "segments"
        segments_dir.mkdir(parents=True, exist_ok=True)

        for pattern in ("seg_*.mp4", "xfade_*.mp4"):
            for old in segments_dir.glob(pattern):
                old.unlink()

        adjusted = compensate_for_transitions(
            block_durations,
            len(blocks),
            self.config.editly_transition_duration,
        )

        segment_files: list[Path] = []
        clip_map = {c.block_id: c for c in clips}

        logger.info(
            "Editly: preparando %d segmentos (FFmpeg, baixa RAM)...",
            len(blocks),
        )
        for i, block in enumerate(blocks, start=1):
            target = adjusted.get(block.id, 7.0)
            downloaded = clip_map.get(block.id)
            if not downloaded or not downloaded.file_path.exists():
                raise FileNotFoundError(f"Clipe ausente para bloco {block.id}")

            seg_path = segments_dir / f"seg_{i:03d}.mp4"
            self.ffmpeg._process_block_segment(downloaded, seg_path, target, segment_index=i)
            segment_files.append(seg_path)
            if i % 10 == 0:
                logger.info("  %d/%d segmentos prontos", i, len(blocks))

        spec_path = segments_dir / "editly_spec.json"
        video_no_audio = segments_dir / "video_no_audio.mp4"
        if video_no_audio.exists():
            video_no_audio.unlink()

        self._write_spec(spec_path, segment_files, adjusted, blocks)
        self._run_editly(spec_path)

        ass_path = self.ffmpeg._write_ass(
            subtitle_cues,
            segments_dir / "burn.ass",
            blocks=blocks,
            block_durations=block_durations,
        )
        temp_output = output_path.with_suffix(".rendering.mp4")
        if temp_output.exists():
            temp_output.unlink()

        logger.info("Editly: queimando legendas + áudio → %s", output_path.name)
        self.ffmpeg._burn_and_mux(
            video_no_audio, audio_path, ass_path, temp_output, render_duration
        )
        temp_output.replace(output_path)

        logger.info("Renderização Editly concluída: %s", output_path)
        return output_path

    def _write_spec(
        self,
        spec_path: Path,
        segment_files: list[Path],
        block_durations: dict[int, float],
        blocks: list,
    ) -> None:
        transitions = list(self.config.editly_transitions)
        transition_dur = self.config.editly_transition_duration
        video_no_audio = spec_path.parent / "video_no_audio.mp4"

        editly_clips: list[dict] = []
        for i, (block, seg_path) in enumerate(zip(blocks, segment_files)):
            duration = block_durations.get(block.id, 7.0)
            clip: dict = {
                "duration": round(duration, 3),
                "layers": [
                    {
                        "type": "video",
                        "path": str(seg_path.resolve()),
                        "resizeMode": "cover",
                    }
                ],
            }
            if i < len(blocks) - 1:
                clip["transition"] = {
                    "name": transitions[i % len(transitions)],
                    "duration": transition_dur,
                }
            editly_clips.append(clip)

        spec = {
            "outPath": str(video_no_audio.resolve()),
            "width": self.config.target_width,
            "height": self.config.target_height,
            "fps": self.config.target_fps,
            "keepSourceAudio": False,
            "enableFfmpegLog": False,
            "verbose": False,
            "fast": self.config.editly_fast,
            "customOutputArgs": [
                "-c:v",
                "libx264",
                "-preset",
                self.config.render_preset,
                "-crf",
                str(self.config.video_crf),
                "-pix_fmt",
                "yuv420p",
            ],
            "defaults": {
                "transition": {
                    "name": transitions[0],
                    "duration": transition_dur,
                }
            },
            "clips": editly_clips,
        }

        spec_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
        logger.info("Editly spec salvo: %s (%d cenas)", spec_path, len(editly_clips))

    def _run_editly(self, spec_path: Path) -> None:
        cmd = find_editly_cli() + [str(spec_path.resolve())]
        ffmpeg_exe = get_ffmpeg()
        ffmpeg_dir = str(Path(ffmpeg_exe).parent)
        env = os.environ.copy()
        env["PATH"] = ffmpeg_dir + os.pathsep + env.get("PATH", "")

        logger.info(
            "Editly: renderizando transições GL (%s)...",
            self.config.editly_transitions[0],
        )
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=str(PROJECT_ROOT),
            env=env,
        )
        if result.returncode != 0:
            tail = (result.stderr or result.stdout or "")[-1200:]
            raise RuntimeError(f"Editly falhou: {' '.join(cmd)}\n{tail}")
