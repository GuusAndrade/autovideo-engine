"""
Etapa 4 — Composição cinematográfica com MoviePy.

Sincroniza clipes com o roteiro, aplica Ken Burns, queima legendas e renderiza.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
from moviepy.editor import (
    AudioFileClip,
    CompositeVideoClip,
    ImageClip,
    VideoFileClip,
    concatenate_videoclips,
    vfx,
)
from PIL import Image, ImageDraw, ImageFont

# Compatibilidade moviepy 1.x + Pillow 10+
if not hasattr(Image, "ANTIALIAS"):
    Image.ANTIALIAS = Image.Resampling.LANCZOS

from autovideo_engine.config import Config
from autovideo_engine.modules.ffmpeg_composer import FFmpegComposer
from autovideo_engine.modules.pexels_downloader import DownloadedClip
from autovideo_engine.modules.script_analyzer import ScriptAnalysis
from autovideo_engine.modules.subtitle_generator import SubtitleCue, SubtitleTrack

logger = logging.getLogger(__name__)

FONT_PATH_CANDIDATES = (
    "/Library/Fonts/BebasNeue-Regular.ttf",
    "/Library/Fonts/Bebas Neue.ttf",
    str(Path.home() / "Library/Fonts/BebasNeue-Regular.ttf"),
    "/System/Library/Fonts/Supplemental/Impact.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)

COLOR_MAP = {
    "yellow": (255, 255, 0, 255),
    "white": (255, 255, 255, 255),
    "black": (0, 0, 0, 255),
}


class VideoComposer:
    """Motor de composição final do documentário."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self._font_path: str | None = None

    def compose(
        self,
        audio_path: str | Path,
        analysis: ScriptAnalysis,
        clips: list[DownloadedClip],
        subtitles: SubtitleTrack,
        output_path: str | Path,
    ) -> Path:
        """Monta e renderiza o vídeo final."""
        audio_path = Path(audio_path)
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if not audio_path.exists():
            raise FileNotFoundError(f"Áudio não encontrado: {audio_path}")

        clip_map = {c.block_id: c for c in clips}
        audio = AudioFileClip(str(audio_path))
        audio_duration = audio.duration

        render_duration, blocks, subtitle_cues = self._apply_preview_limits(
            audio_duration, analysis.blocks, subtitles.cues
        )
        if render_duration < audio_duration:
            audio = audio.subclip(0, render_duration)
            logger.info(
                "Preview: renderizando apenas os primeiros %.0fs de %.0fs",
                render_duration,
                audio_duration,
            )

        block_durations = self._scale_block_durations(analysis, render_duration, blocks)

        if self.config.low_memory_render:
            if self.config.editly_enabled:
                try:
                    from autovideo_engine.modules.editly_composer import (
                        EditlyComposer,
                        EditlyNotFoundError,
                    )

                    logger.info("Modo Editly: transições GL entre cenas")
                    EditlyComposer(self.config).compose(
                        audio_path=audio_path,
                        analysis=analysis,
                        clips=clips,
                        subtitles=subtitles,
                        output_path=output_path,
                        render_duration=render_duration,
                        blocks=blocks,
                        block_durations=block_durations,
                        subtitle_cues=subtitle_cues,
                    )
                    audio.close()
                    return output_path
                except EditlyNotFoundError as exc:
                    logger.warning("%s — fallback para crossfade FFmpeg", exc)
                except RuntimeError as exc:
                    logger.warning("Editly falhou (%s) — fallback para crossfade FFmpeg", exc)
                    self.config.crossfade_enabled = True

            logger.info("Modo baixa RAM: compositor FFmpeg (1 bloco por vez)")
            FFmpegComposer(self.config).compose(
                audio_path=audio_path,
                analysis=analysis,
                clips=clips,
                subtitles=subtitles,
                output_path=output_path,
                render_duration=render_duration,
                blocks=blocks,
                block_durations=block_durations,
                subtitle_cues=subtitle_cues,
            )
            audio.close()
            return output_path

        video_clips = self._build_video_sequence(blocks, block_durations, clip_map)

        base_video = concatenate_videoclips(video_clips, method="compose")
        base_video = base_video.set_duration(render_duration)

        subtitle_clips = self._build_subtitle_clips(subtitle_cues, base_video.size)
        final = CompositeVideoClip([base_video, *subtitle_clips], size=base_video.size)
        final = final.set_audio(audio)
        final = final.set_duration(render_duration)

        mode_label = "preview 720p" if self.config.preview_mode else "final"
        temp_output = output_path.with_suffix(".rendering.mp4")
        if temp_output.exists():
            temp_output.unlink()
        if output_path.exists() and output_path.stat().st_size < 1024 * 1024:
            output_path.unlink()

        logger.info("Renderizando (%s) → %s", mode_label, output_path)
        final.write_videofile(
            str(temp_output),
            fps=self.config.target_fps,
            codec="libx264",
            audio_codec="aac",
            preset=self.config.render_preset,
            threads=1,
            logger=None,
            ffmpeg_params=[
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                "-profile:v",
                "high",
                "-level",
                "4.0",
            ],
        )
        temp_output.replace(output_path)

        for clip in video_clips:
            clip.close()
        base_video.close()
        final.close()
        audio.close()

        logger.info("Renderização concluída: %s", output_path)
        return output_path

    def _apply_preview_limits(
        self,
        audio_duration: float,
        blocks: list,
        cues: list[SubtitleCue],
    ) -> tuple[float, list, list[SubtitleCue]]:
        """Limita duração, blocos e legendas no modo preview."""
        max_duration = self.config.preview_max_duration_sec
        if not self.config.preview_mode or max_duration is None:
            return audio_duration, blocks, cues

        render_duration = min(audio_duration, max_duration)

        total_estimated = sum(b.estimated_duration_sec for b in blocks)
        if total_estimated <= 0:
            keep_count = max(1, int(len(blocks) * render_duration / audio_duration))
            trimmed_blocks = blocks[:keep_count]
        else:
            scale = render_duration / total_estimated
            trimmed_blocks = []
            accumulated = 0.0
            for block in blocks:
                if accumulated >= render_duration:
                    break
                trimmed_blocks.append(block)
                accumulated += block.estimated_duration_sec * scale
            if not trimmed_blocks:
                trimmed_blocks = blocks[:1]

        trimmed_cues = [
            SubtitleCue(
                start=cue.start,
                end=min(cue.end, render_duration),
                text=cue.text,
            )
            for cue in cues
            if cue.start < render_duration
        ]

        return render_duration, trimmed_blocks, trimmed_cues

    def _scale_block_durations(
        self,
        analysis: ScriptAnalysis,
        audio_duration: float,
        blocks: list | None = None,
    ) -> dict[int, float]:
        """Escala durações estimadas para coincidir com o áudio real."""
        active_blocks = blocks if blocks is not None else analysis.blocks
        total_estimated = sum(b.estimated_duration_sec for b in active_blocks)
        if total_estimated <= 0:
            per_block = audio_duration / max(len(active_blocks), 1)
            return {b.id: per_block for b in active_blocks}

        scale = audio_duration / total_estimated
        durations = {b.id: b.estimated_duration_sec * scale for b in active_blocks}

        # Corrige arredondamento para somar exatamente ao áudio
        drift = audio_duration - sum(durations.values())
        if active_blocks:
            last_id = active_blocks[-1].id
            durations[last_id] = max(0.5, durations[last_id] + drift)

        return durations

    def _build_video_sequence(
        self,
        blocks: list,
        durations: dict[int, float],
        clip_map: dict[int, DownloadedClip],
    ) -> list[VideoFileClip]:
        """Carrega, ajusta duração e aplica Ken Burns em cada clipe."""
        sequence: list[VideoFileClip] = []

        for block in blocks:
            target = durations.get(block.id, 7.0)
            downloaded = clip_map.get(block.id)

            if downloaded is None or not downloaded.file_path.exists():
                raise FileNotFoundError(f"Clipe ausente para bloco {block.id}")

            clip = VideoFileClip(str(downloaded.file_path))
            clip = self._fit_clip_duration(clip, target)
            clip = clip.resize((self.config.target_width, self.config.target_height))
            fade = self.config.clip_fade_duration
            if target > fade * 2:
                clip = clip.fadein(fade).fadeout(fade)
            if self.config.ken_burns_enabled:
                clip = apply_ken_burns(clip, zoom_ratio=self.config.ken_burns_zoom)
            sequence.append(clip)

        return sequence

    def _fit_clip_duration(self, clip: VideoFileClip, target: float) -> VideoFileClip:
        """Corta ou desacelera levemente o clipe para preencher o bloco."""
        if clip.duration > target:
            return clip.subclip(0, target)

        if clip.duration < target * 0.95:
            # Desacelera suavemente (mín. 70% da velocidade original)
            speed_factor = max(clip.duration / target, 0.7)
            slowed = clip.fx(vfx.speedx, speed_factor)
            if slowed.duration < target:
                return slowed.set_duration(target)
            return slowed.subclip(0, target)

        return clip.set_duration(target)

    def _build_subtitle_clips(
        self, cues: list[SubtitleCue], video_size: tuple[int, int]
    ) -> list[ImageClip]:
        """Renderiza legendas com PIL (sem ImageMagick)."""
        subtitle_clips: list[ImageClip] = []
        max_width = int(video_size[0] * 0.88)
        y_pos = int(video_size[1] * 0.80)

        for cue in cues:
            duration = max(cue.end - cue.start, 0.05)
            frame = self._render_subtitle_image(cue.text, max_width)
            clip = ImageClip(frame[:, :, :3]).set_duration(duration).set_start(cue.start)
            mask = frame[:, :, 3] / 255.0
            clip = clip.set_mask(ImageClip(mask, ismask=True))
            clip = clip.set_position(("center", y_pos))
            subtitle_clips.append(clip)

        return subtitle_clips

    def _load_font(self, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        path = self._resolve_font_path()
        if path:
            return ImageFont.truetype(path, size)
        logger.warning("Usando fonte padrão do sistema para legendas.")
        return ImageFont.load_default()

    def _resolve_font_path(self) -> str | None:
        if self._font_path is not None:
            return self._font_path or None
        for candidate in FONT_PATH_CANDIDATES:
            if Path(candidate).exists():
                self._font_path = candidate
                logger.info("Fonte de legenda: %s", candidate)
                return candidate
        self._font_path = ""
        return None

    def _render_subtitle_image(self, text: str, max_width: int) -> np.ndarray:
        """Gera frame RGBA com texto centralizado e borda."""
        font = self._load_font(self.config.subtitle_fontsize)
        text = text.upper().strip()
        fill = COLOR_MAP.get(self.config.subtitle_color, COLOR_MAP["yellow"])
        stroke = COLOR_MAP.get(self.config.subtitle_stroke_color, COLOR_MAP["black"])

        probe = Image.new("RGBA", (max_width, 10), (0, 0, 0, 0))
        draw = ImageDraw.Draw(probe)
        lines = self._wrap_text(text, font, max_width - 40, draw)

        line_height = self.config.subtitle_fontsize + 12
        img_height = max(line_height * len(lines) + 20, self.config.subtitle_fontsize + 20)
        img = Image.new("RGBA", (max_width, img_height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        y = 10
        for line in lines:
            bbox = draw.textbbox((0, 0), line, font=font)
            line_w = bbox[2] - bbox[0]
            x = (max_width - line_w) // 2
            draw.text(
                (x, y),
                line,
                font=font,
                fill=fill,
                stroke_width=self.config.subtitle_stroke_width,
                stroke_fill=stroke,
            )
            y += line_height

        return np.array(img)

    @staticmethod
    def _wrap_text(
        text: str,
        font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
        max_width: int,
        draw: ImageDraw.ImageDraw,
    ) -> list[str]:
        words = text.split()
        if not words:
            return [""]
        lines: list[str] = []
        current: list[str] = []
        for word in words:
            candidate = " ".join(current + [word])
            bbox = draw.textbbox((0, 0), candidate, font=font)
            if bbox[2] - bbox[0] <= max_width:
                current.append(word)
            else:
                if current:
                    lines.append(" ".join(current))
                current = [word]
        if current:
            lines.append(" ".join(current))
        return lines


def apply_ken_burns(clip: VideoFileClip, zoom_ratio: float = 0.12) -> VideoFileClip:
    """
    Efeito Ken Burns — zoom lento contínuo progressivo.

    A função aplica zoom linear de 1.0 até (1 + zoom_ratio) ao longo
    da duração do clipe, mantendo o centro como ponto focal.
    """
    duration = clip.duration or 1.0

    def transform(get_frame, t):
        frame = get_frame(t)
        progress = min(t / duration, 1.0)
        zoom = 1.0 + zoom_ratio * progress

        fh, fw = frame.shape[:2]
        new_h = max(1, int(fh / zoom))
        new_w = max(1, int(fw / zoom))
        y1 = (fh - new_h) // 2
        x1 = (fw - new_w) // 2

        cropped = frame[y1 : y1 + new_h, x1 : x1 + new_w]
        img = Image.fromarray(cropped)
        img = img.resize((fw, fh), Image.Resampling.LANCZOS)
        return np.array(img)

    return clip.fl(transform)
