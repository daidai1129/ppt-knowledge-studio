#!/usr/bin/env python3
"""Calibrate undersized text from source/render ink-height ratios."""

from __future__ import annotations

import argparse
import json
import math
import shutil
from pathlib import Path
from typing import Any

from PIL import Image


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def parse_rgb(value: Any) -> tuple[int, int, int] | None:
    text = str(value or "").strip().lstrip("#")
    if len(text) != 6:
        return None
    try:
        return tuple(int(text[index : index + 2], 16) for index in (0, 2, 4))
    except ValueError:
        return None


def scaled_box(
    box: list[Any],
    source_size: tuple[int, int],
    image_size: tuple[int, int],
) -> tuple[int, int, int, int]:
    source_width, source_height = source_size
    image_width, image_height = image_size
    x, y, width, height = (float(value) for value in box)
    left = round(x * image_width / source_width)
    top = round(y * image_height / source_height)
    right = round((x + width) * image_width / source_width)
    bottom = round((y + height) * image_height / source_height)
    return (
        max(0, left),
        max(0, top),
        min(image_width, right),
        min(image_height, bottom),
    )


def measure_ink(
    image: Image.Image,
    box: list[Any],
    source_size: tuple[int, int],
    target: tuple[int, int, int],
    threshold: int,
) -> dict[str, Any]:
    left, top, right, bottom = scaled_box(box, source_size, image.size)
    crop = image.crop((left, top, right, bottom)).convert("RGB")
    width, height = crop.size
    if width <= 1 or height <= 1:
        return {"reliable": False, "reason": "empty-crop"}

    threshold_sq = threshold * threshold
    row_counts = [0] * height
    column_counts = [0] * width
    matched = 0
    target_red, target_green, target_blue = target
    pixels = crop.load()
    for y in range(height):
        for x in range(width):
            red, green, blue = pixels[x, y]
            distance_sq = (
                (red - target_red) ** 2
                + (green - target_green) ** 2
                + (blue - target_blue) ** 2
            )
            if distance_sq > threshold_sq:
                continue
            row_counts[y] += 1
            column_counts[x] += 1
            matched += 1

    coverage = matched / (width * height)
    if coverage < 0.003:
        return {
            "reliable": False,
            "reason": "too-few-text-color-pixels",
            "coverage": coverage,
        }
    if coverage > 0.55:
        return {
            "reliable": False,
            "reason": "text-color-matches-background",
            "coverage": coverage,
        }

    minimum_row_pixels = max(2, round(width * 0.004))
    minimum_column_pixels = max(2, round(height * 0.05))
    rows = [
        index
        for index, count in enumerate(row_counts)
        if count >= minimum_row_pixels
    ]
    columns = [
        index
        for index, count in enumerate(column_counts)
        if count >= minimum_column_pixels
    ]
    if not rows or not columns:
        return {
            "reliable": False,
            "reason": "no-stable-ink-span",
            "coverage": coverage,
        }
    return {
        "reliable": True,
        "ink_height_px": rows[-1] - rows[0] + 1,
        "ink_width_px": columns[-1] - columns[0] + 1,
        "coverage": round(coverage, 6),
    }


def has_word_content(text: str) -> bool:
    return any(character.isalnum() for character in text)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Compare source and first-render text ink in matching boxes, then enlarge "
            "only reliably measured undersized native text."
        )
    )
    parser.add_argument("page_dir")
    parser.add_argument("--source", default="source.png")
    parser.add_argument("--rendered", default="rendered/slide_001.png")
    parser.add_argument("--map", dest="map_name", default="page_element_map.json")
    parser.add_argument("--report", default="font-size-calibration.json")
    parser.add_argument("--threshold", type=int, default=90)
    parser.add_argument("--minimum-scale", type=float, default=1.06)
    parser.add_argument("--maximum-scale", type=float, default=1.35)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    page_dir = Path(args.page_dir).expanduser().resolve()
    source_path = page_dir / args.source
    rendered_path = page_dir / args.rendered
    map_path = page_dir / args.map_name
    report_path = page_dir / args.report
    if not source_path.is_file():
        raise FileNotFoundError(source_path)
    if not rendered_path.is_file():
        raise FileNotFoundError(rendered_path)
    if not map_path.is_file():
        raise FileNotFoundError(map_path)

    payload = read_json(map_path)
    canvas = payload.get("canvas_px")
    if not isinstance(canvas, list) or len(canvas) != 2:
        raise ValueError("page_element_map.json requires canvas_px=[width,height]")
    source_size = (int(canvas[0]), int(canvas[1]))
    source = Image.open(source_path).convert("RGB")
    rendered = Image.open(rendered_path).convert("RGB")

    adjustments: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for element in payload.get("elements", []):
        if not isinstance(element, dict):
            continue
        if (
            element.get("kind") != "text"
            or element.get("decision") != "source-text-only"
        ):
            continue
        element_id = str(element.get("id") or "")
        text = str(element.get("text") or "")
        box = element.get("box_px")
        size_value = element.get("font_size_px")
        color = parse_rgb(element.get("color"))
        if not has_word_content(text):
            skipped.append({"id": element_id, "reason": "punctuation-or-symbol-only"})
            continue
        if (
            not isinstance(box, list)
            or len(box) != 4
            or not isinstance(size_value, (int, float))
            or color is None
        ):
            skipped.append({"id": element_id, "reason": "missing-box-size-or-color"})
            continue

        source_ink = measure_ink(source, box, source_size, color, args.threshold)
        rendered_ink = measure_ink(rendered, box, source_size, color, args.threshold)
        if not source_ink.get("reliable") or not rendered_ink.get("reliable"):
            skipped.append(
                {
                    "id": element_id,
                    "reason": "unreliable-ink-measurement",
                    "source": source_ink,
                    "rendered": rendered_ink,
                }
            )
            continue

        rendered_height = float(rendered_ink["ink_height_px"])
        rendered_width = float(rendered_ink["ink_width_px"])
        height_scale = float(source_ink["ink_height_px"]) / rendered_height
        width_scale = float(source_ink["ink_width_px"]) / rendered_width
        if abs(height_scale - width_scale) > 0.30:
            skipped.append(
                {
                    "id": element_id,
                    "reason": "height-width-scale-disagreement",
                    "height_scale": round(height_scale, 4),
                    "width_scale": round(width_scale, 4),
                }
            )
            continue
        if not (args.minimum_scale <= height_scale <= args.maximum_scale):
            skipped.append(
                {
                    "id": element_id,
                    "reason": "scale-outside-safe-enlarge-range",
                    "height_scale": round(height_scale, 4),
                    "width_scale": round(width_scale, 4),
                }
            )
            continue

        current_size = float(size_value)
        box_height = float(box[3])
        proposed_size = current_size * height_scale
        safe_size = min(proposed_size, box_height * 1.20)
        new_size = round(safe_size, 1)
        if new_size <= current_size + 0.4 or not math.isfinite(new_size):
            continue
        adjustments.append(
            {
                "id": element_id,
                "text": text,
                "font_size_px_before": current_size,
                "font_size_px_after": new_size,
                "height_scale": round(height_scale, 4),
                "width_scale": round(width_scale, 4),
                "source_ink": source_ink,
                "rendered_ink": rendered_ink,
            }
        )
        if not args.dry_run:
            element["font_size_px"] = new_size

    report = {
        "schema_version": 1,
        "method": "source-vs-first-render-text-color-ink-height",
        "dry_run": bool(args.dry_run),
        "adjusted_count": len(adjustments),
        "skipped_count": len(skipped),
        "adjustments": adjustments,
        "skipped": skipped,
    }
    if not args.dry_run and adjustments:
        backup_path = page_dir / "page_element_map.pre-font-calibration.json"
        if not backup_path.exists():
            shutil.copy2(map_path, backup_path)
        write_json(map_path, payload)
    write_json(report_path, report)
    print(
        f"font_calibration adjusted={len(adjustments)} "
        f"skipped={len(skipped)} dry_run={bool(args.dry_run)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
