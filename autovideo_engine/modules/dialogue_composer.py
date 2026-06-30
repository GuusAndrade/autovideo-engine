"""
Compositor de diálogo — imagens locais + Ken Burns + alternância por falante.

Canal Encontros Eternos (MVP grátis: sem image-to-video).
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

import imageio_ffmpeg

from autovideo_engine.config import Config
from autovideo_engine.modules.color_grade import get_color_filter
from autovideo_engine.modules.dialogue_parser import DialogueEpisode, TimedDialogueLine
from autovideo_engine.modules.ffmpeg_composer import FFmpegComposer
from autovideo_engine.modules.subtitle_generator import SubtitleTrack

logger = logging.getLogger(__name__)

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".m4v"}
MEDIA_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS


def list_character_media(folder: Path) -> list[tuple[Path, str]]:
    """Lista mídia por slot (01, 02…). Vídeo tem prioridade sobre imagem no mesmo stem."""
    if not folder.is_dir():
        return []
    stems: set[str] = set()
    for path in folder.iterdir():
        if path.is_file() and path.suffix.lower() in MEDIA_EXTENSIONS:
            stems.add(path.stem)

    slots: list[tuple[Path, str]] = []
    for stem in sorted(stems):
        for ext in VIDEO_EXTENSIONS:
            candidate = folder / f"{stem}{ext}"
            if candidate.exists():
                slots.append((candidate, "video"))
                break
        else:
            for ext in IMAGE_EXTENSIONS:
                candidate = folder / f"{stem}{ext}"
                if candidate.exists():
                    slots.append((candidate, "image"))
                    break
    return slots


def list_character_images(folder: Path) -> list[Path]:
    return [path for path, kind in list_character_media(folder) if kind == "image"]


def pick_media_for_line(
    episode: DialogueEpisode,
    line: TimedDialogueLine,
    speaker_counters: dict[str, int],
) -> tuple[Path, str]:
    folder = episode.character_assets(line.speaker)
    media = list_character_media(folder)
    if not media:
        raise FileNotFoundError(
            f"Sem mídia em {folder}. "
            f"Adicione .mp4 (Leonardo animado) ou .jpg/.png (veja assets/eternal/prompts.md)."
        )
    idx = speaker_counters.get(line.speaker, 0)
    speaker_counters[line.speaker] = idx + 1
    return media[idx % len(media)]


def pick_image_for_line(
    episode: DialogueEpisode,
    line: TimedDialogueLine,
    speaker_counters: dict[str, int],
) -> Path:
    path, kind = pick_media_for_line(episode, line, speaker_counters)
    if kind != "image":
        raise FileNotFoundError(
            f"Esperava imagem em {path.parent}, mas encontrou vídeo {path.name}."
        )
    return path


class DialogueComposer:
    """Monta vídeo alternando arte do personagem que fala."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        self._ffmpeg_helper = FFmpegComposer(config)

    def compose(
        self,
        episode: DialogueEpisode,
        timed_lines: list[TimedDialogueLine],
        audio_path: Path,
        subtitles: SubtitleTrack,
        output_path: Path,
    ) -> Path:
        segments_dir = self.config.cache_dir / "dialogue_segments" / episode.episode_id
        segments_dir.mkdir(parents=True, exist_ok=True)

        for old in segments_dir.glob("line_*.mp4"):
            old.unlink()

        speaker_counters: dict[str, int] = {}
        segment_files: list[Path] = []

        logger.info("Diálogo: renderizando %d cenas...", len(timed_lines))
        for i, line in enumerate(timed_lines, start=1):
            duration = max(0.5, line.end - line.start)
            media_path, media_kind = pick_media_for_line(episode, line, speaker_counters)
            seg = segments_dir / f"line_{i:03d}.mp4"
            if media_kind == "video":
                self._render_video_segment(media_path, seg, duration, segment_index=i)
            else:
                self._render_still_segment(media_path, seg, duration, segment_index=i)
            segment_files.append(seg)
            if i % 10 == 0:
                logger.info("  %d/%d cenas prontas", i, len(timed_lines))

        video_no_audio = segments_dir / "video_no_audio.mp4"
        self._concat_segments(segment_files, video_no_audio)

        ass_path = segments_dir / "burn.ass"
        cues = subtitles.cues
        self._ffmpeg_helper._write_ass(cues, ass_path)

        render_duration = probe_duration_safe(audio_path)
        temp_output = output_path.with_suffix(".rendering.mp4")
        if temp_output.exists():
            temp_output.unlink()

        logger.info("Diálogo: legendas + áudio → %s", output_path.name)
        self._ffmpeg_helper._burn_and_mux(
            video_no_audio, audio_path, ass_path, temp_output, render_duration
        )
        temp_output.replace(output_path)
        logger.info("Vídeo de diálogo concluído: %s", output_path)
        return output_path

    def _render_still_segment(
        self, image: Path, dest: Path, duration: float, segment_index: int
    ) -> None:
        vf = self._build_image_filter(duration, segment_index)
        self._run([
            self.ffmpeg, "-y",
            "-loop", "1",
            "-i", str(image.resolve()),
            "-t", f"{duration:.3f}",
            "-vf", vf,
            "-an",
            *self._encode_args(),
            "-threads", "1",
            str(dest),
        ])

    def _build_image_filter(self, duration: float, segment_index: int) -> str:
        w, h = self.config.target_width, self.config.target_height
        fps = self.config.target_fps
        filters: list[str] = [
            f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos",
            f"crop={w}:{h}",
            f"fps={fps}",
        ]

        if self.config.ken_burns_enabled and duration > 0.5:
            frames = max(2, int(round(duration * fps)))
            zoom = self.config.ken_burns_zoom
            if segment_index % 2 == 0:
                z_expr = f"min({1 + zoom:.4f},1+{zoom:.4f}*on/{frames})"
            else:
                z_expr = f"max(1.0,{1 + zoom:.4f}-{zoom:.4f}*on/{frames})"
            filters.append(
                f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                f":d={frames}:s={w}x{h}:fps={fps}"
            )

        if self.config.color_grade_enabled:
            grade = get_color_filter(True, self.config.color_grade_preset)
            if grade:
                filters.append(grade)

        if self.config.sharpen_enabled:
            filters.append("unsharp=5:5:0.45:5:5:0.0")

        fade = self.config.clip_fade_duration
        if fade > 0 and duration > fade * 2:
            fade_out = max(0.0, duration - fade)
            filters.append(f"fade=t=in:st=0:d={fade:.3f}")
            filters.append(f"fade=t=out:st={fade_out:.3f}:d={fade:.3f}")

        return ",".join(filters)

    def _render_video_segment(
        self, video: Path, dest: Path, duration: float, segment_index: int
    ) -> None:
        vf = self._build_video_filter(duration, segment_index)
        source_duration = probe_duration_safe(video)
        cmd = [self.ffmpeg, "-y"]
        if source_duration + 0.05 < duration:
            cmd.extend(["-stream_loop", "-1"])
        cmd.extend([
            "-i", str(video.resolve()),
            "-t", f"{duration:.3f}",
            "-vf", vf,
            "-an",
            *self._encode_args(),
            "-threads", "1",
            str(dest),
        ])
        self._run(cmd)

    def _build_video_filter(self, duration: float, segment_index: int) -> str:
        w, h = self.config.target_width, self.config.target_height
        fps = self.config.target_fps
        filters: list[str] = [
            f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos",
            f"crop={w}:{h}",
            f"fps={fps}",
        ]

        if self.config.color_grade_enabled:
            grade = get_color_filter(True, self.config.color_grade_preset)
            if grade:
                filters.append(grade)

        if self.config.sharpen_enabled:
            filters.append("unsharp=5:5:0.45:5:5:0.0")

        fade = self.config.clip_fade_duration
        if fade > 0 and duration > fade * 2:
            fade_out = max(0.0, duration - fade)
            filters.append(f"fade=t=in:st=0:d={fade:.3f}")
            filters.append(f"fade=t=out:st={fade_out:.3f}:d={fade:.3f}")

        return ",".join(filters)

    def _concat_segments(self, segments: list[Path], output: Path) -> None:
        concat_list = output.parent / "concat_dialogue.txt"
        concat_list.write_text(
            "\n".join(f"file '{p.resolve()}'" for p in segments),
            encoding="utf-8",
        )
        self._run([
            self.ffmpeg, "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(concat_list),
            "-map", "0:v:0",
            "-c", "copy",
            str(output),
        ])

    def _encode_args(self) -> list[str]:
        return [
            "-c:v", "libx264",
            "-preset", self.config.render_preset,
            "-crf", str(self.config.video_crf),
            "-pix_fmt", "yuv420p",
        ]

    def _run(self, cmd: list[str]) -> None:
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(
                f"FFmpeg falhou: {' '.join(cmd[-6:])}\n{result.stderr[-800:]}"
            )


def probe_duration_safe(path: Path) -> float:
    from autovideo_engine.modules.audio_utils import probe_duration

    return probe_duration(path)
