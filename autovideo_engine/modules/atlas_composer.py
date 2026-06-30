"""Compositor Atlas — zoom no fundo + Atlas nítido em camada separada."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

import imageio_ffmpeg

from autovideo_engine.config import Config
from autovideo_engine.modules.atlas_assets import (
    atlas_root,
    load_manifest,
    matte_cache_dir,
    matte_character,
    resolve_asset,
    should_flip_character,
)
from autovideo_engine.modules.dialogue_composer import probe_duration_safe
from autovideo_engine.modules.ffmpeg_composer import FFmpegComposer
from autovideo_engine.modules.subtitle_generator import SubtitleTrack

logger = logging.getLogger(__name__)


def build_bg_motion_chain(
    width: int,
    height: int,
    fps: int,
    duration: float,
    camera: dict,
) -> str:
    """Ken Burns só no fundo — personagem não passa pelo zoompan."""
    frames = max(2, int(round(duration * fps)))
    upscale = int(camera.get("upscale", 8))
    render_scale = float(camera.get("render_scale", 2.0))
    rw, rh = int(width * render_scale), int(height * render_scale)
    uw, uh = width * upscale, height * upscale
    motion = camera.get("motion", "zoom_in")

    base = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height}"
    )

    if motion == "none":
        return f"{base},fps={fps}"

    zoom_base = f"scale={uw}:{uh}:flags=lanczos,"
    down = f",scale={width}:{height}:flags=lanczos,fps={fps}"

    if motion == "pan_left":
        pan = float(camera.get("pan_fraction", 0.04))
        z = 1.0 + pan
        return (
            f"{base},{zoom_base}"
            f"zoompan=z='{z:.4f}':x='(iw-iw/zoom)*on/{frames}'"
            f":y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s={rw}x{rh}:fps={fps}"
            + down
        )

    if motion == "pan_right":
        pan = float(camera.get("pan_fraction", 0.04))
        z = 1.0 + pan
        return (
            f"{base},{zoom_base}"
            f"zoompan=z='{z:.4f}':x='(iw-iw/zoom)*({frames}-on)/{frames}'"
            f":y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s={rw}x{rh}:fps={fps}"
            + down
        )

    zoom_end = float(camera.get("scale", 1.12))
    zoom_delta = max(0.0, zoom_end - 1.0)
    z_expr = f"min({zoom_end:.4f},1+{zoom_delta:.4f}*on/{frames})"
    return (
        f"{base},{zoom_base}"
        f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d={frames}:s={rw}x{rh}:fps={fps}"
        + down
    )


def build_sharp_character_chain(
    char_h: int,
    *,
    flip: bool = False,
    upscale: int = 2,
    sharpen: bool = True,
) -> str:
    """Escala o personagem em alta res e aplica sharpen leve."""
    hi = max(char_h, char_h * max(1, upscale))
    chain = f"scale=-1:{hi}:flags=lanczos,scale=-1:{char_h}:flags=lanczos"
    if sharpen:
        chain += ",unsharp=5:5:0.55:5:5:0.0"
    if flip:
        chain += ",hflip"
    return chain + ",format=rgba"


def build_scene_filter_complex(
    width: int,
    height: int,
    fps: int,
    duration: float,
    camera: dict,
    char_h: int,
    margin: int,
    *,
    flip: bool = False,
    char_upscale: int = 2,
    char_sharpen: bool = True,
) -> str:
    bg_chain = build_bg_motion_chain(width, height, fps, duration, camera)
    char_chain = build_sharp_character_chain(
        char_h,
        flip=flip,
        upscale=char_upscale,
        sharpen=char_sharpen,
    )
    return (
        f"[0:v]{bg_chain}[bg];"
        f"[1:v]{char_chain}[chr];"
        f"[bg][chr]overlay=(W-w)/2:H-h-{margin}:format=auto,format=yuv420p"
    )


class AtlasComposer:
    """Renderiza cenas Atlas e monta o episódio com legendas."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        self._ffmpeg_helper = FFmpegComposer(config)
        self._atlas_dir = atlas_root(config)
        self._manifest = load_manifest(config)
        self._matte_dir = matte_cache_dir(config)

    def compose(
        self,
        timed_scenes: list,
        audio_path: Path,
        subtitles: SubtitleTrack,
        output_path: Path,
        *,
        episode_id: str,
    ) -> Path:
        segments_dir = self.config.cache_dir / "atlas_segments" / episode_id
        segments_dir.mkdir(parents=True, exist_ok=True)

        for old in segments_dir.glob("scene_*.mp4"):
            old.unlink()

        segment_files: list[Path] = []
        w, h = self.config.target_width, self.config.target_height
        fps = self.config.target_fps

        logger.info("Atlas: renderizando %d cenas (fundo dinâmico + personagem nítido)...", len(timed_scenes))
        for i, scene in enumerate(timed_scenes, start=1):
            duration = max(0.5, scene.end - scene.start)
            seg = segments_dir / f"scene_{scene.index:03d}.mp4"
            self._render_scene(
                background=scene.background,
                emotion=scene.emotion,
                camera=scene.camera,
                output=seg,
                duration=duration,
                width=w,
                height=h,
                fps=fps,
            )
            segment_files.append(seg)
            if i % 5 == 0 or i == len(timed_scenes):
                logger.info("  %d/%d cenas prontas", i, len(timed_scenes))

        video_no_audio = segments_dir / "video_no_audio.mp4"
        self._concat_segments(segment_files, video_no_audio)

        ass_path = segments_dir / "burn.ass"
        self._ffmpeg_helper._write_ass(subtitles.cues, ass_path)

        render_duration = probe_duration_safe(audio_path)
        temp_output = output_path.with_suffix(".rendering.mp4")
        if temp_output.exists():
            temp_output.unlink()

        logger.info("Atlas: legendas + áudio → %s", output_path.name)
        self._ffmpeg_helper._burn_and_mux(
            video_no_audio, audio_path, ass_path, temp_output, render_duration
        )
        temp_output.replace(output_path)
        logger.info("Vídeo Atlas concluído: %s", output_path)
        return output_path

    def _render_scene(
        self,
        *,
        background: str,
        emotion: str,
        camera: str,
        output: Path,
        duration: float,
        width: int,
        height: int,
        fps: int,
    ) -> None:
        comp = self._manifest.get("composition", {})
        bg_path = resolve_asset(
            self._manifest, "background", background, atlas_dir=self._atlas_dir
        )
        char_path = resolve_asset(
            self._manifest, "emotion", emotion, atlas_dir=self._atlas_dir
        )
        char_matte = matte_character(char_path, self._manifest, self._matte_dir)

        char_scale = float(comp.get("character_scale", 0.55))
        char_h = max(1, int(height * char_scale))
        margin = int(comp.get("character_margin_bottom", 40))
        flip = should_flip_character(self._manifest, emotion)
        char_upscale = int(comp.get("character_upscale", 2))
        char_sharpen = bool(comp.get("character_sharpen", True))

        cameras = self._manifest.get("cameras", {})
        cam = cameras.get(camera, cameras.get("slow_zoom", {}))

        filter_complex = build_scene_filter_complex(
            width,
            height,
            fps,
            duration,
            cam,
            char_h,
            margin,
            flip=flip,
            char_upscale=char_upscale,
            char_sharpen=char_sharpen and self.config.sharpen_enabled,
        )

        output.parent.mkdir(parents=True, exist_ok=True)
        self._run([
            self.ffmpeg, "-y",
            "-loop", "1", "-i", str(bg_path.resolve()),
            "-loop", "1", "-i", str(char_matte.resolve()),
            "-t", f"{duration:.3f}",
            "-filter_complex", filter_complex,
            "-an",
            *self._encode_args(),
            str(output.resolve()),
        ])

    def _concat_segments(self, segments: list[Path], output: Path) -> None:
        concat_list = output.parent / "concat_atlas.txt"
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


def render_scene(
    *,
    background: str,
    emotion: str,
    output: Path,
    duration: float = 8.0,
    width: int = 1920,
    height: int = 1080,
    fps: int = 24,
    camera: str = "slow_zoom",
    config: Config | None = None,
) -> Path:
    """API de teste — renderiza uma cena isolada."""
    cfg = config or Config()
    cfg.target_width = width
    cfg.target_height = height
    cfg.target_fps = fps
    if not cfg.sharpen_enabled:
        cfg.sharpen_enabled = True
    composer = AtlasComposer(cfg)
    composer._render_scene(
        background=background,
        emotion=emotion,
        camera=camera,
        output=output,
        duration=duration,
        width=width,
        height=height,
        fps=fps,
    )
    return output
