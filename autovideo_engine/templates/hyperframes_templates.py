"""Templates HTML para composições HyperFrames (canal eternal)."""

from __future__ import annotations

import html
import json
from pathlib import Path


def placeholder_gradient(speaker: str, index: int) -> str:
    """Gradiente escuro por personagem — teste sem imagens Leonardo."""
    palettes = {
        "Davi": ("#1a1208", "#3d2b1f", "#8b6914"),
        "Paulo": ("#0a0f1a", "#1a2744", "#4a6fa5"),
        "Moisés": ("#0f1410", "#1e3328", "#6b8f71"),
        "default": ("#0d0d12", "#1a1a24", "#3d3d52"),
    }
    c1, c2, c3 = palettes.get(speaker, palettes["default"])
    angle = (index * 37) % 360
    return f"linear-gradient({angle}deg, {c1} 0%, {c2} 55%, {c3} 100%)"


def build_dialogue_html(
    *,
    duration: float,
    width: int,
    height: int,
    speaker: str,
    line_index: int,
    image_rel: str | None,
    gradient_css: str | None,
    zoom_in: bool,
) -> str:
    """Gera index.html seekable para uma fala de diálogo."""
    dur = max(0.5, round(duration, 3))
    scale_from = 1.0 if zoom_in else 1.14
    scale_to = 1.14 if zoom_in else 1.0

    if image_rel:
        bg_block = f"""
      <div id="bg-wrap" class="clip" data-start="0" data-duration="{dur}" data-track-index="0"
           style="position:absolute;inset:0;overflow:hidden;">
        <img id="bg" src="{html.escape(image_rel)}" alt=""
             style="width:100%;height:100%;object-fit:cover;transform-origin:center center;" />
      </div>"""
    else:
        grad = gradient_css or placeholder_gradient(speaker, line_index)
        bg_block = f"""
      <div id="bg-wrap" class="clip" data-start="0" data-duration="{dur}" data-track-index="0"
           style="position:absolute;inset:0;background:{grad};"></div>"""

    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={width}, height={height}" />
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
    <style>
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{
        margin: 0; width: {width}px; height: {height}px;
        overflow: hidden; background: #000;
      }}
      #vignette {{
        position: absolute; inset: 0; pointer-events: none;
        background: radial-gradient(ellipse at center, transparent 40%, rgba(0,0,0,0.72) 100%);
      }}
      #grain {{
        position: absolute; inset: 0; pointer-events: none; opacity: 0.06;
        background-image: url("data:image/svg+xml,%3Csvg viewBox='0 0 256 256' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='4' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E");
      }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{dur}"
         data-width="{width}" data-height="{height}">
      {bg_block}
      <div id="vignette" class="clip" data-start="0" data-duration="{dur}" data-track-index="1"></div>
      <div id="grain" class="clip" data-start="0" data-duration="{dur}" data-track-index="2"></div>
    </div>
    <script>
      window.__timelines = window.__timelines || {{}};
      const tl = gsap.timeline({{ paused: true }});
      const target = document.getElementById("bg") || document.getElementById("bg-wrap");
      tl.fromTo(target,
        {{ scale: {scale_from} }},
        {{ scale: {scale_to}, duration: {dur}, ease: "none" }},
        0
      );
      tl.fromTo("#vignette",
        {{ opacity: 0.85 }},
        {{ opacity: 1, duration: {dur * 0.4}, ease: "sine.inOut" }},
        0
      );
      window.__timelines["main"] = tl;
    </script>
  </body>
</html>
"""


HYPERFRAMES_JSON = """{
  "$schema": "https://hyperframes.heygen.com/schema/hyperframes.json",
  "registry": "https://raw.githubusercontent.com/heygen-com/hyperframes/main/registry",
  "paths": {
    "blocks": "compositions",
    "components": "compositions/components",
    "assets": "assets"
  }
}
"""


def write_hyperframes_project(
    project_dir: Path,
    *,
    duration: float,
    width: int,
    height: int,
    speaker: str,
    line_index: int,
    image_path: Path | None,
) -> None:
    project_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = project_dir / "assets"
    assets_dir.mkdir(exist_ok=True)

    image_rel: str | None = None
    if image_path and image_path.exists():
        dest_img = assets_dir / "scene.jpg"
        if image_path.suffix.lower() in (".jpg", ".jpeg"):
            import shutil
            shutil.copy2(image_path, dest_img)
        else:
            import shutil
            dest_img = assets_dir / f"scene{image_path.suffix.lower()}"
            shutil.copy2(image_path, dest_img)
        image_rel = f"assets/{dest_img.name}"

    zoom_in = line_index % 2 == 0
    html_content = build_dialogue_html(
        duration=duration,
        width=width,
        height=height,
        speaker=speaker,
        line_index=line_index,
        image_rel=image_rel,
        gradient_css=placeholder_gradient(speaker, line_index) if not image_rel else None,
        zoom_in=zoom_in,
    )

    (project_dir / "hyperframes.json").write_text(HYPERFRAMES_JSON, encoding="utf-8")
    (project_dir / "index.html").write_text(html_content, encoding="utf-8")
    (project_dir / "meta.json").write_text(
        json.dumps({"speaker": speaker, "line": line_index, "duration": duration}),
        encoding="utf-8",
    )
