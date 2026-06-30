"""
Compositor de baixo uso de memória — usa FFmpeg direto (sem MoviePy composite).

Evita carregar dezenas de clipes + centenas de legendas na RAM.
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

import imageio_ffmpeg

from autovideo_engine.config import Config
from autovideo_engine.modules.audio_utils import probe_duration
from autovideo_engine.modules.color_grade import get_color_filter
from autovideo_engine.modules.pexels_downloader import DownloadedClip
from autovideo_engine.modules.script_analyzer import ScriptAnalysis, ScriptBlock
from autovideo_engine.modules.subtitle_generator import SubtitleCue, SubtitleTrack
from autovideo_engine.modules.visual_assets import ensure_scanlines_overlay

logger = logging.getLogger(__name__)


def get_ffmpeg() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


class FFmpegComposer:
    """Monta vídeo final via FFmpeg — uso de RAM ~500MB–2GB."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.ffmpeg = get_ffmpeg()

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

        for old in segments_dir.glob("seg_*.mp4"):
            old.unlink()
        for old in segments_dir.glob("xfade_*.mp4"):
            old.unlink()

        segment_files: list[Path] = []
        clip_map = {c.block_id: c for c in clips}

        logger.info("FFmpeg: processando %d blocos (1 por vez, baixa RAM)...", len(blocks))
        for i, block in enumerate(blocks, start=1):
            target = block_durations.get(block.id, 7.0)
            downloaded = clip_map.get(block.id)
            if not downloaded or not downloaded.file_path.exists():
                raise FileNotFoundError(f"Clipe ausente para bloco {block.id}")

            seg_path = segments_dir / f"seg_{i:03d}.mp4"
            self._process_block_segment(downloaded, seg_path, target, segment_index=i)
            segment_files.append(seg_path)
            if i % 10 == 0:
                logger.info("  %d/%d segmentos prontos", i, len(blocks))

        video_no_audio = segments_dir / "video_no_audio.mp4"
        if self.config.crossfade_enabled and len(segment_files) > 1:
            logger.info(
                "FFmpeg: crossfade %.1fs entre %d cenas...",
                self.config.crossfade_duration,
                len(segment_files),
            )
            self._concat_with_crossfade(segment_files, video_no_audio)
        else:
            concat_list = segments_dir / "concat.txt"
            concat_list.write_text(
                "\n".join(f"file '{p.resolve()}'" for p in segment_files),
                encoding="utf-8",
            )
            self._run([
                self.ffmpeg, "-y", "-f", "concat", "-safe", "0",
                "-i", str(concat_list),
                "-map", "0:v:0",
                "-c", "copy",
                "-write_tmcd", "0",
                "-metadata:s:v:0", "timecode=",
                str(video_no_audio),
            ])

        ass_path = self._write_ass(
            subtitle_cues,
            segments_dir / "burn.ass",
            blocks=blocks,
            block_durations=block_durations,
        )
        temp_output = output_path.with_suffix(".rendering.mp4")
        if temp_output.exists():
            temp_output.unlink()

        logger.info("FFmpeg: queimando legendas + áudio → %s", output_path.name)
        self._burn_and_mux(video_no_audio, audio_path, ass_path, temp_output, render_duration)
        temp_output.replace(output_path)

        logger.info("Renderização concluída: %s", output_path)
        return output_path

    def _build_segment_filter(self, duration: float, segment_index: int) -> str:
        w, h = self.config.target_width, self.config.target_height
        fps = self.config.target_fps
        filters: list[str] = [
            f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos",
            f"crop={w}:{h}",
            f"fps={fps}",
        ]

        if self.config.ken_burns_enabled and duration > 1.0:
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

        if self.config.vignette_enabled:
            filters.append("vignette=angle=PI/5:mode=forward")

        if self.config.color_grade_enabled:
            grade = get_color_filter(True, self.config.color_grade_preset)
            if grade:
                filters.append(grade)

        if self.config.sharpen_enabled:
            filters.append("unsharp=5:5:0.55:5:5:0.0")

        fade = self.config.clip_fade_duration
        if fade > 0 and duration > fade * 2 and not self.config.crossfade_enabled:
            fade_out_start = max(0.0, duration - fade)
            filters.append(f"fade=t=in:st=0:d={fade:.3f}")
            filters.append(f"fade=t=out:st={fade_out_start:.3f}:d={fade:.3f}")

        return ",".join(filters)

    def _process_block_segment(
        self,
        clip: DownloadedClip,
        dest: Path,
        duration: float,
        segment_index: int = 1,
    ) -> None:
        """Monta segmento do bloco — cutaway A/B ou clipe único."""
        use_dual = (
            self.config.dual_clips_enabled
            and clip.secondary_path is not None
            and clip.secondary_path.exists()
        )
        if use_dual and duration > 2.0:
            self._process_dual_segment(
                clip.file_path,
                clip.secondary_path,
                dest,
                duration,
                segment_index,
            )
        else:
            self._process_single_segment(
                clip.file_path, dest, duration, segment_index
            )

    def _process_dual_segment(
        self,
        src_a: Path,
        src_b: Path,
        dest: Path,
        duration: float,
        segment_index: int,
    ) -> None:
        """Dois clipes por bloco com crossfade interno (cutaway)."""
        cross = min(self.config.crossfade_duration, duration * 0.12)
        half = duration / 2.0
        part_dur = half + cross / 2.0
        tmp_a = dest.with_suffix(".a.mp4")
        tmp_b = dest.with_suffix(".b.mp4")
        for tmp in (tmp_a, tmp_b):
            if tmp.exists():
                tmp.unlink()

        self._process_single_segment(src_a, tmp_a, part_dur, segment_index)
        self._process_single_segment(src_b, tmp_b, part_dur, segment_index + 1)

        offset = max(0.0, probe_duration(tmp_a) - cross)
        self._run([
            self.ffmpeg, "-y",
            "-i", str(tmp_a),
            "-i", str(tmp_b),
            "-filter_complex",
            f"[0:v][1:v]xfade=transition=fade:duration={cross:.3f}:offset={offset:.3f}[v]",
            "-map", "[v]",
            *self._video_encode_args(),
            "-an",
            "-write_tmcd", "0",
            "-metadata:s:v:0", "timecode=",
            str(dest),
        ])
        tmp_a.unlink(missing_ok=True)
        tmp_b.unlink(missing_ok=True)

    def _process_single_segment(
        self, src: Path, dest: Path, duration: float, segment_index: int = 1
    ) -> None:
        """Gera segmento com duração exata — repete clipe curto do Pexels se necessário."""
        vf = self._build_segment_filter(duration, segment_index)
        self._run([
            self.ffmpeg, "-y",
            "-stream_loop", "-1",
            "-i", str(src),
            "-t", f"{duration:.3f}",
            "-map", "0:v:0",
            "-vf", vf,
            "-an",
            *self._video_encode_args(),
            "-threads", "1",
            "-write_tmcd", "0",
            "-metadata:s:v:0", "timecode=",
            str(dest),
        ])

    def _process_segment(
        self, src: Path, dest: Path, duration: float, segment_index: int = 1
    ) -> None:
        """Compat: delega para segmento único."""
        self._process_single_segment(src, dest, duration, segment_index)

    def _concat_with_crossfade(
        self, segment_files: list[Path], output: Path
    ) -> None:
        crossfade = self.config.crossfade_duration
        current = segment_files[0]

        for idx, nxt in enumerate(segment_files[1:], start=1):
            cur_dur = probe_duration(current)
            offset = max(0.0, cur_dur - crossfade)
            merged = current.parent / f"xfade_{idx:03d}.mp4"
            self._run([
                self.ffmpeg, "-y",
                "-i", str(current),
                "-i", str(nxt),
                "-filter_complex",
                f"[0:v][1:v]xfade=transition=fade:duration={crossfade:.3f}:offset={offset:.3f}[v]",
                "-map", "[v]",
                *self._video_encode_args(),
                "-an",
                "-write_tmcd", "0",
                "-metadata:s:v:0", "timecode=",
                str(merged),
            ])
            if idx > 1:
                current.unlink(missing_ok=True)
            current = merged

        if output.exists():
            output.unlink()
        current.replace(output)

    def _video_encode_args(self) -> list[str]:
        return [
            "-c:v", "libx264",
            "-preset", self.config.render_preset,
            "-crf", str(self.config.video_crf),
            "-pix_fmt", "yuv420p",
        ]

    def _burn_and_mux(
        self,
        video: Path,
        audio: Path,
        subs: Path,
        output: Path,
        duration: float,
    ) -> None:
        subs_escaped = str(subs.resolve()).replace(":", "\\:").replace("'", "\\'")
        w, h = self.config.target_width, self.config.target_height

        scanlines_path: Path | None = None
        if self.config.scanlines_enabled:
            scanlines_path = ensure_scanlines_overlay(
                self.config.assets_dir / "scanlines.png", w, h
            )

        if scanlines_path:
            chain = f"[0:v]ass={subs_escaped}[vsub]"
            if self.config.film_grain_enabled:
                chain += ";[vsub]noise=c0s=4:c0f=t+u[vgrain]"
                vlabel = "vgrain"
            else:
                vlabel = "vsub"
            chain += f";[{vlabel}][1:v]overlay=0:0:format=auto,format=yuv420p[vout]"
            self._run([
                self.ffmpeg, "-y",
                "-i", str(video),
                "-i", str(scanlines_path),
                "-i", str(audio),
                "-t", f"{duration:.3f}",
                "-filter_complex", chain,
                "-map", "[vout]",
                "-map", "2:a:0",
                *self._video_encode_args(),
                "-movflags", "+faststart",
                "-profile:v", "high",
                "-level", "4.0",
                "-c:a", "aac",
                "-b:a", "192k",
                "-threads", "1",
                "-write_tmcd", "0",
                "-metadata:s:v:0", "timecode=",
                str(output),
            ])
            return

        vf = f"ass={subs_escaped}"
        if self.config.film_grain_enabled:
            vf += ",noise=c0s=4:c0f=t+u"

        self._run([
            self.ffmpeg, "-y",
            "-i", str(video),
            "-i", str(audio),
            "-t", f"{duration:.3f}",
            "-vf", vf,
            "-map", "0:v:0",
            "-map", "1:a:0",
            *self._video_encode_args(),
            "-movflags", "+faststart",
            "-profile:v", "high",
            "-level", "4.0",
            "-c:a", "aac",
            "-b:a", "192k",
            "-threads", "1",
            "-write_tmcd", "0",
            "-metadata:s:v:0", "timecode=",
            str(output),
        ])

    def _write_ass(
        self,
        cues: list[SubtitleCue],
        path: Path,
        blocks: list | None = None,
        block_durations: dict[int, float] | None = None,
    ) -> Path:
        w, h = self.config.target_width, self.config.target_height
        ass_fontsize = max(26, min(36, round(self.config.subtitle_fontsize * 0.85)))
        pop_fontsize = max(44, min(58, round(self.config.subtitle_fontsize * 1.35)))
        # MarginV ASS = px da borda inferior (↑ = mais alto). YouTube 16:9: ≥150px recomendado.
        margin_v = max(72, int(self.config.subtitle_margin_v * h / 1080))
        header = (
            "[Script Info]\n"
            "ScriptType: v4.00+\n"
            f"PlayResX: {w}\n"
            f"PlayResY: {h}\n"
            "WrapStyle: 0\n"
            "\n"
            "[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
            "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
            "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
            "MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Default,Impact,{ass_fontsize},&H0000FFFF,&H000000FF,&H00000000,"
            f"&H80000000,-1,0,0,0,100,100,0,0,1,2,0,2,60,60,{margin_v},1\n"
            f"Style: Keyword,Impact,{pop_fontsize},&H00FFFFFF,&H000000FF,&H00000000,"
            f"&H96000000,-1,0,0,0,100,100,0,0,1,3,0,8,80,80,180,1\n"
            "\n"
            "[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        )
        events: list[str] = []

        if self.config.keyword_pop_enabled and blocks and block_durations:
            t = 0.0
            for block in blocks:
                dur = block_durations.get(block.id, 7.0)
                label = _keyword_pop_label(block)
                if label and dur > 0.5:
                    pop_end = min(t + self.config.keyword_pop_duration, t + dur * 0.6)
                    events.append(
                        f"Dialogue: 0,{_ass_time(t)},{_ass_time(pop_end)},Keyword,,0,0,0,,"
                        f"{{\\fad(350,350)}}{label}"
                    )
                t += dur

        for cue in cues:
            text = _wrap_subtitle(cue.text)
            events.append(
                f"Dialogue: 0,{_ass_time(cue.start)},{_ass_time(cue.end)},"
                f"Default,,0,0,0,,{text}"
            )
        path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
        return path

    @staticmethod
    def _write_srt(cues: list[SubtitleCue], path: Path) -> Path:
        lines: list[str] = []
        for i, cue in enumerate(cues, start=1):
            lines.append(str(i))
            lines.append(f"{_srt_time(cue.start)} --> {_srt_time(cue.end)}")
            lines.append(cue.text.upper())
            lines.append("")
        path.write_text("\n".join(lines), encoding="utf-8")
        return path

    def _run(self, cmd: list[str]) -> None:
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(
                f"FFmpeg falhou: {' '.join(cmd[-4:])}\n{result.stderr[-800:]}"
            )


def _srt_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _ass_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    cs = int(round((seconds % 1) * 100))
    if cs >= 100:
        cs = 0
        s += 1
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _wrap_subtitle(text: str, max_chars: int = 38) -> str:
    words = text.upper().split()
    lines: list[str] = []
    current: list[str] = []
    length = 0
    for word in words:
        add = len(word) + (1 if current else 0)
        if current and length + add > max_chars:
            lines.append(" ".join(current))
            current = [word]
            length = len(word)
        else:
            current.append(word)
            length += add
    if current:
        lines.append(" ".join(current))
    return "\\N".join(lines)


def _keyword_pop_label(block: ScriptBlock) -> str:
    """Texto curto para pop no início de cada bloco."""
    if block.keywords:
        raw = block.keywords[0].upper().strip()
        if len(raw) <= 28:
            return raw
        return " ".join(raw.split()[:3])

    words = [w for w in block.text.upper().split() if len(w) > 3][:3]
    return " ".join(words) if words else ""
