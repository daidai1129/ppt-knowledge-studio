#!/usr/bin/env python3
"""Render PPTX slides to PNG with Microsoft PowerPoint on Windows."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Render a PPTX to one PNG per slide")
    parser.add_argument("pptx")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--map", help="Optional page_element_map.json used for exact pixels")
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    args = parser.parse_args()

    source = Path(args.pptx).resolve()
    output = Path(args.out_dir).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    output.mkdir(parents=True, exist_ok=True)
    try:
        import win32com.client  # type: ignore
    except ImportError as exc:
        raise RuntimeError("pywin32 is required for PowerPoint rendering on Windows") from exc

    app = win32com.client.DispatchEx("PowerPoint.Application")
    # PowerPoint rejects Application.Visible = 0 on current Office builds.
    # Open the presentation WithWindow=False instead.
    app.Visible = 1
    presentation = None
    try:
        presentation = app.Presentations.Open(str(source), WithWindow=False)
        width = args.width
        height = args.height
        map_path = Path(args.map).resolve() if args.map else source.parent / "page_element_map.json"
        if width is None and height is None and map_path.is_file():
            payload = json.loads(map_path.read_text(encoding="utf-8-sig"))
            canvas = payload.get("canvas_px")
            if isinstance(canvas, list) and len(canvas) == 2:
                width, height = int(canvas[0]), int(canvas[1])
        slide_width = float(presentation.PageSetup.SlideWidth)
        slide_height = float(presentation.PageSetup.SlideHeight)
        if width is None and height is None:
            width = 1600
            height = round(width * slide_height / slide_width)
        elif width is None:
            width = round(int(height) * slide_width / slide_height)
        elif height is None:
            height = round(int(width) * slide_height / slide_width)
        for index in range(1, presentation.Slides.Count + 1):
            target = output / f"slide_{index:03d}.png"
            presentation.Slides(index).Export(str(target), "PNG", int(width), int(height))
    finally:
        if presentation is not None:
            presentation.Close()
        app.Quit()
    rendered = sorted(output.glob("slide_*.png"))
    if not rendered:
        raise RuntimeError("PowerPoint produced no rendered slides")
    print(f"rendered={len(rendered)} out_dir={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
