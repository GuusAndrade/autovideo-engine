"""
Compositor HyperFrames — motion GSAP por fala (canal Encontros Eternos).

Renderiza cada linha do diálogo como composição HTML → MP4 via `npx hyperframes render`.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path

from autovideo_engine.config import Config
from autovideo_engine.modules.dialogue_composer import (
    DialogueComposer,
    list_character_media,
    pick_media_for_line,
    probe_duration_safe,
)
from autovideo_engine.modules.dialogue_parser import DialogueEpisode, TimedDialogueLine
from autovideo_engine.modules.ffmpeg_composer import FFmpegComposer
from autovideo_engine.modules.subtitle_generator import SubtitleTrack
from autovideo_engine.templates.hyperframes_templates import write_hyperframes_project

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def resolve_hyperframes_ffmpeg_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Define HYPERFRAMES_FFMPEG_PATH / FFPROBE quando não há brew no PATH."""
    out = dict(base_env or os.environ)

    if not out.get("HYPERFRAMES_FFMPEG_PATH") and not shutil.which("ffmpeg"):
        for rel in (
            "node_modules/@ffmpeg-installer/darwin-arm64/ffmpeg",
            "node_modules/@ffmpeg-installer/ffmpeg/ffmpeg",
        ):
            path = PROJECT_ROOT / rel
            if path.exists():
                out["HYPERFRAMES_FFMPEG_PATH"] = str(path.resolve())
                break
        if not out.get("HYPERFRAMES_FFMPEG_PATH"):
            import imageio_ffmpeg

            out["HYPERFRAMES_FFMPEG_PATH"] = str(
                Path(imageio_ffmpeg.get_ffmpeg_exe()).resolve()
            )

    if not out.get("HYPERFRAMES_FFPROBE_PATH") and not shutil.which("ffprobe"):
        for rel in (
            "node_modules/@ffprobe-installer/darwin-arm64/ffprobe",
            "node_modules/ffprobe-installer/ffprobe",
        ):
            path = PROJECT_ROOT / rel
            if path.exists():
                out["HYPERFRAMES_FFPROBE_PATH"] = str(path.resolve())
                break

    ffmpeg_dir = str(
        Path(out.get("HYPERFRAMES_FFMPEG_PATH", shutil.which("ffmpeg") or "")).parent
    )
    if ffmpeg_dir and ffmpeg_dir != ".":
        out["PATH"] = ffmpeg_dir + os.pathsep + out.get("PATH", "")

    return out


class HyperFramesNotFoundError(RuntimeError):
    """HyperFrames CLI não disponível."""


def find_hyperframes_cmd() -> list[str]:
    local = PROJECT_ROOT / "node_modules" / ".bin" / "hyperframes"
    if local.exists():
        return [str(local)]
    global_bin = shutil.which("hyperframes")
    if global_bin:
        return [global_bin]
    npx = shutil.which("npx")
    if npx:
        return [npx, "--yes", "hyperframes@0.6.114"]
    raise HyperFramesNotFoundError(
        "HyperFrames não encontrado. Rode: npm install (na raiz do projeto)"
    )


def pick_media_optional(
    episode: DialogueEpisode,
    line: TimedDialogueLine,
    speaker_counters: dict[str, int],
    allow_placeholder: bool,
) -> tuple[Path, str] | None:
    folder = episode.character_assets(line.speaker)
    media = list_character_media(folder)
    if not media:
        if allow_placeholder:
            return None
        raise FileNotFoundError(
            f"Sem mídia em {folder}. Use --placeholder ou adicione .mp4/.jpg "
            f"(veja assets/eternal/prompts.md)."
        )
    idx = speaker_counters.get(line.speaker, 0)
    speaker_counters[line.speaker] = idx + 1
    return media[idx % len(media)]


class HyperFramesDialogueComposer:
    """Monta vídeo com motion HyperFrames por fala."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self._ffmpeg_helper = FFmpegComposer(config)
        self._fallback = DialogueComposer(config)

    def compose(
        self,
        episode: DialogueEpisode,
        timed_lines: list[TimedDialogueLine],
        audio_path: Path,
        subtitles: SubtitleTrack,
        output_path: Path,
    ) -> Path:
        try:
            find_hyperframes_cmd()
        except HyperFramesNotFoundError:
            logger.warning("HyperFrames ausente — fallback Ken Burns FFmpeg")
            return self._fallback.compose(
                episode, timed_lines, audio_path, subtitles, output_path
            )

        work_root = self.config.cache_dir / "hyperframes" / episode.episode_id
        segments_dir = work_root / "segments"
        segments_dir.mkdir(parents=True, exist_ok=True)

        speaker_counters: dict[str, int] = {}
        segment_files: list[Path] = []

        logger.info(
            "HyperFrames: renderizando %d cenas (vídeo Leonardo / GSAP / placeholder)...",
            len(timed_lines),
        )
        for i, line in enumerate(timed_lines, start=1):
            duration = max(0.5, line.end - line.start)
            media = pick_media_optional(
                episode,
                line,
                speaker_counters,
                allow_placeholder=self.config.hyperframes_placeholder,
            )
            seg = segments_dir / f"line_{i:03d}.mp4"
            if media and media[1] == "video":
                self._render_video_line(seg, media[0], line, duration, i)
            else:
                image = media[0] if media else None
                project_dir = work_root / f"line_{i:03d}"
                self._render_line(project_dir, seg, image, line, duration, i)
            segment_files.append(seg)
            if i % 5 == 0:
                logger.info("  %d/%d cenas HyperFrames prontas", i, len(timed_lines))

        video_no_audio = work_root / "video_no_audio.mp4"
        self._fallback._concat_segments(segment_files, video_no_audio)

        ass_path = work_root / "burn.ass"
        self._ffmpeg_helper._write_ass(subtitles.cues, ass_path)

        temp_output = output_path.with_suffix(".rendering.mp4")
        if temp_output.exists():
            temp_output.unlink()

        render_duration = probe_duration_safe(audio_path)
        logger.info("HyperFrames: legendas + áudio → %s", output_path.name)
        self._ffmpeg_helper._burn_and_mux(
            video_no_audio, audio_path, ass_path, temp_output, render_duration
        )
        temp_output.replace(output_path)
        logger.info("Vídeo HyperFrames concluído: %s", output_path)
        return output_path

    def _render_video_line(
        self,
        output_mp4: Path,
        video: Path,
        line: TimedDialogueLine,
        duration: float,
        line_index: int,
    ) -> None:
        if output_mp4.exists() and output_mp4.stat().st_size > 1024:
            return
        logger.info(
            "  [%03d] %s — vídeo Leonardo (%s, loop se necessário)",
            line_index,
            line.speaker,
            video.name,
        )
        self._fallback._render_video_segment(video, output_mp4, duration, line_index)

    def _render_line(
        self,
        project_dir: Path,
        output_mp4: Path,
        image: Path | None,
        line: TimedDialogueLine,
        duration: float,
        line_index: int,
    ) -> None:
        if output_mp4.exists() and output_mp4.stat().st_size > 1024:
            return

        write_hyperframes_project(
            project_dir,
            duration=duration,
            width=self.config.target_width,
            height=self.config.target_height,
            speaker=line.speaker,
            line_index=line_index,
            image_path=image,
        )

        cmd = find_hyperframes_cmd() + [
            "render",
            str(project_dir.resolve()),
            "-o",
            str(output_mp4.resolve()),
            "-f",
            str(self.config.target_fps),
            "-q",
            self.config.hyperframes_quality,
            "--workers",
            str(self.config.hyperframes_workers),
            "--quiet",
        ]
        if self.config.hyperframes_low_memory:
            cmd.append("--low-memory-mode")

        env = resolve_hyperframes_ffmpeg_env(os.environ.copy())

        label = line.speaker
        if image:
            logger.info("  [%03d] %s — HyperFrames (%s)", line_index, label, image.name)
        else:
            logger.info("  [%03d] %s — HyperFrames (placeholder)", line_index, label)

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=str(PROJECT_ROOT),
            env=env,
        )
        if result.returncode != 0:
            tail = (result.stderr or result.stdout or "")[-1500:]
            raise RuntimeError(f"HyperFrames falhou linha {line_index}: {tail}")
