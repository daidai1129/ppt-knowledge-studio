#!/usr/bin/env python3
"""Render numbered element boxes over the source image for one-pass review."""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from page_contract import (
    box_px,
    decision_counts,
    elements,
    path_command_points,
    points_px,
    read_json,
    write_json,
)


COLORS = {
    "source-text-only": "#ff8c00",
    "editable-ppt-shape": "#00a6d6",
    "generated-asset-sheet-png": "#e6007e",
    "intentional-omit": "#777777",
}


def load_font(size: int) -> ImageFont.ImageFont:
    for name in ("arial.ttf", "msyh.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("page_dir")
    parser.add_argument("--map", default="page_element_map.json")
    parser.add_argument("--source", default="source.png")
    parser.add_argument("--out", default="page-element-map-overlay.png")
    args = parser.parse_args()

    page_dir = Path(args.page_dir).expanduser().resolve()
    payload = read_json(page_dir / args.map)
    image = Image.open(page_dir / args.source).convert("RGB")
    draw = ImageDraw.Draw(image)
    font = load_font(max(12, round(min(image.size) / 65)))

    page_elements = elements(payload)
    for index, item in enumerate(page_elements, start=1):
        decision = str(item.get("decision", ""))
        color = COLORS.get(decision, "#ff0000")
        box = box_px(item)
        points = points_px(item)
        path_points = path_command_points(item)
        if box is not None:
            x, y, width, height = box
            draw.rectangle(
                (round(x), round(y), round(x + width), round(y + height)),
                outline=color,
                width=max(2, round(min(image.size) / 500)),
            )
            label_xy = (round(x), max(0, round(y) - font.size - 4))
            if str(item.get("kind")) == "path" and path_points:
                draw.line(path_points, fill=color, width=3)
        elif points is not None:
            x1, y1, x2, y2 = points
            draw.line((x1, y1, x2, y2), fill=color, width=3)
            label_xy = (round(min(x1, x2)), max(0, round(min(y1, y2)) - font.size - 4))
        else:
            continue
        label = f"{index}:{item.get('id', '?')}"
        bounds = draw.textbbox(label_xy, label, font=font)
        draw.rectangle(bounds, fill="#ffffff")
        draw.text(label_xy, label, fill=color, font=font)

    output = page_dir / args.out
    image.save(output)
    write_json(
        page_dir / "page-element-map-summary.json",
        {
            "schema_version": 1,
            "element_count": len(page_elements),
            "decision_counts": decision_counts(page_elements),
            "overlay": output.name,
            "review_instruction": (
                "Inspect the overlay once against source.png. Add missing atomic text, "
                "structure, and visual objects to page_element_map.json before generation."
            ),
        },
    )
    print(f"overlay={output} elements={len(page_elements)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
