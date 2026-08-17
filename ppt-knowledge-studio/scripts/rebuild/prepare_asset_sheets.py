#!/usr/bin/env python3
"""Build adaptive, safely spaced keyed sheets from page_element_map.json."""

from __future__ import annotations

import argparse
import math
from pathlib import Path
from statistics import median

from PIL import Image

from page_contract import box_px, elements, read_json, sha256_file, write_json


MAX_ASSETS_PER_SHEET = 8
MAX_COMPLEXITY_POINTS = 8
CELL_SIZE = (480, 360)
SAFE_SIZE = (300, 220)
WHITE_KEY = "#FFFFFF"
PRESERVE_WHITE_KEY = "#E6E6E6"
COMPLEX_ROLES = {
    "cover",
    "photo",
    "illustration",
    "scientific-figure",
    "device",
    "complex-chart",
    "texture",
}


def adaptive_grid(count: int) -> tuple[int, int]:
    if count <= 0:
        return 0, 0
    cols = min(3, max(1, math.ceil(math.sqrt(count))))
    rows = math.ceil(count / cols)
    return cols, rows


def contain(image: Image.Image, size: tuple[int, int], background: str) -> Image.Image:
    content = image.convert("RGB")
    content.thumbnail(SAFE_SIZE, Image.Resampling.LANCZOS)
    cell = Image.new("RGB", size, background)
    cell.paste(content, ((size[0] - content.width) // 2, (size[1] - content.height) // 2))
    return cell


def infer_alpha_mode(item: dict, crop: Image.Image) -> str:
    explicit = str(item.get("alpha_mode", "auto")).strip().lower()
    if explicit in {"white-key", "preserve-white"}:
        return explicit

    wording = " ".join(
        str(item.get(key, ""))
        for key in ("description", "prompt_hint", "brand_text")
    ).lower()
    white_words = ("white", "white-filled", "white fill", "白色", "白底", "白圈", "白色填充")
    if any(word in wording for word in white_words):
        return "preserve-white"

    rgb = crop.convert("RGB")
    width, height = rgb.size
    pixels = rgb.load()
    border: list[tuple[int, int, int]] = []
    step = max(1, min(width, height) // 80)
    for x in range(0, width, step):
        border.extend((pixels[x, 0], pixels[x, height - 1]))
    for y in range(0, height, step):
        border.extend((pixels[0, y], pixels[width - 1, y]))
    border_color = tuple(round(median(color[channel] for color in border)) for channel in range(3))
    border_is_dark_or_colored = max(border_color) - min(border_color) > 18 or sum(border_color) / 3 < 220
    if border_is_dark_or_colored:
        inset_x = max(1, round(width * 0.08))
        inset_y = max(1, round(height * 0.08))
        total = 0
        bright = 0
        for y in range(inset_y, max(inset_y + 1, height - inset_y)):
            for x in range(inset_x, max(inset_x + 1, width - inset_x)):
                total += 1
                color = pixels[x, y]
                if min(color) >= 238 and max(color) - min(color) <= 12:
                    bright += 1
        if bright / max(1, total) >= 0.02:
            return "preserve-white"
    return "white-key"


def complexity_points(item: dict) -> int:
    return 2 if str(item.get("visual_role", "")).strip() in COMPLEX_ROLES else 1


def make_batches(items: list[dict]) -> list[tuple[str, list[dict]]]:
    batches: list[tuple[str, list[dict]]] = []
    for alpha_mode in ("white-key", "preserve-white"):
        candidates = [item for item in items if item["_alpha_mode"] == alpha_mode]
        batch: list[dict] = []
        points = 0
        for item in candidates:
            item_points = complexity_points(item)
            if batch and (
                len(batch) >= MAX_ASSETS_PER_SHEET
                or points + item_points > MAX_COMPLEXITY_POINTS
            ):
                batches.append((alpha_mode, batch))
                batch = []
                points = 0
            batch.append(item)
            points += item_points
        if batch:
            batches.append((alpha_mode, batch))
    return batches


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("page_dir")
    parser.add_argument("--map", default="page_element_map.json")
    parser.add_argument("--source", default="source.png")
    parser.add_argument("--out-dir", default="reference-asset-sheets")
    args = parser.parse_args()

    page_dir = Path(args.page_dir).expanduser().resolve()
    map_path = page_dir / args.map
    source_path = page_dir / args.source
    payload = read_json(map_path)
    source = Image.open(source_path).convert("RGB")
    generated = [
        item
        for item in elements(payload)
        if item.get("decision") == "generated-asset-sheet-png"
    ]
    generated.sort(
        key=lambda item: (
            int(item.get("reading_order", 10**9)),
            int(item.get("z_index", 0)),
        )
    )
    out_dir = page_dir / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    generated_dir = page_dir / "generated-asset-sheets"
    generated_dir.mkdir(parents=True, exist_ok=True)

    prepared: list[dict] = []
    for item in generated:
        source_box = box_px(item)
        if source_box is None:
            raise ValueError("every generated asset requires box_px")
        x, y, width, height = source_box
        left = max(0, min(source.width - 1, round(x)))
        top = max(0, min(source.height - 1, round(y)))
        right = max(left + 1, min(source.width, round(x + width)))
        bottom = max(top + 1, min(source.height, round(y + height)))
        enriched = dict(item)
        enriched["_source_crop_box"] = [left, top, right, bottom]
        enriched["_alpha_mode"] = infer_alpha_mode(item, source.crop((left, top, right, bottom)))
        prepared.append(enriched)

    sheets: list[dict] = []
    jobs: list[dict] = []
    for sheet_index, (alpha_mode, group) in enumerate(make_batches(prepared), start=1):
        key_background = PRESERVE_WHITE_KEY if alpha_mode == "preserve-white" else WHITE_KEY
        cols, rows = adaptive_grid(len(group))
        sheet = Image.new("RGB", (cols * CELL_SIZE[0], rows * CELL_SIZE[1]), key_background)
        cells: list[dict] = []
        for cell_index, item in enumerate(group):
            item_id = str(item.get("id", "")).strip()
            source_box = box_px(item)
            if not item_id or source_box is None:
                raise ValueError("every generated asset requires id and box_px")
            left, top, right, bottom = item["_source_crop_box"]
            col, row = cell_index % cols, cell_index // cols
            sheet.paste(
                contain(source.crop((left, top, right, bottom)), CELL_SIZE, key_background),
                (col * CELL_SIZE[0], row * CELL_SIZE[1]),
            )
            text_policy = str(item.get("text_policy", "none")).strip().lower()
            if text_policy not in {"none", "native-overlay", "brand-locked"}:
                text_policy = "none"
            if text_policy == "brand-locked":
                brand_text = str(item.get("brand_text", "")).strip()
                brand_reason = str(item.get("brand_lock_reason", "")).strip()
                if not brand_text or not brand_reason:
                    text_policy = "native-overlay"
            instruction = {
                "none": "remove every letter, word, number and label",
                "native-overlay": "remove every letter, word, number and label; leave clean space for native PPT text",
                "brand-locked": f"retain only inseparable brand text {item.get('brand_text')!r}; add no other text",
            }[text_policy]
            visual_role = str(item.get("visual_role", "complex-visual")).strip()
            cells.append(
                {
                    "asset_id": item_id,
                    "description": str(item.get("description", item_id)),
                    "prompt_hint": str(item.get("prompt_hint", "")),
                    "visual_role": visual_role,
                    "text_policy": text_policy,
                    "text_instruction": instruction,
                    "alpha_mode": alpha_mode,
                    "key_background": key_background,
                    "source_box_px": [left, top, right - left, bottom - top],
                    "target_box_px": source_box,
                    "cell": cell_index + 1,
                    "row": row,
                    "col": col,
                    "cell_box_px": [
                        col * CELL_SIZE[0],
                        row * CELL_SIZE[1],
                        CELL_SIZE[0],
                        CELL_SIZE[1],
                    ],
                    "safe_box_px": [
                        col * CELL_SIZE[0] + (CELL_SIZE[0] - SAFE_SIZE[0]) // 2,
                        row * CELL_SIZE[1] + (CELL_SIZE[1] - SAFE_SIZE[1]) // 2,
                        SAFE_SIZE[0],
                        SAFE_SIZE[1],
                    ],
                }
            )

        sheet_id = f"asset-sheet-{sheet_index:02d}"
        reference_path = out_dir / f"reference_asset_sheet_{sheet_index:02d}.png"
        prompt_path = out_dir / f"asset_sheet_{sheet_index:02d}.prompt.txt"
        generated_path = generated_dir / f"generated_asset_sheet_{sheet_index:02d}.png"
        sheet.save(reference_path)
        contracts = "\n".join(
            f"- Cell {cell['cell']}: {cell['asset_id']} [{cell['visual_role']}] — "
            f"{cell['description']}"
            + (f"; {cell['prompt_hint']}" if cell["prompt_hint"] else "")
            + f"; {cell['text_instruction']}"
            for cell in cells
        )
        prompt_path.write_text(
            (
                 f"Recreate exactly {len(cells)} independent visual assets from the attached "
                 f"{cols}-column by {rows}-row reference sheet, cell by cell. Preserve each "
                "corresponding object's silhouette, colors, proportions, stroke weight, "
                "internal cutouts, perspective and padding. Keep the same cell order. "
                 f"Use a perfectly uniform {key_background} background. Put exactly one "
                 "complete isolated object in each occupied cell. Keep every object centered "
                 "inside the middle 60% of its original slot and leave a broad empty gutter "
                 "on all four sides. Preserve the exact row, column and empty-slot layout; "
                 "never compact, reflow or redistribute objects between rows. Do not merge, omit, "
                "duplicate, invent, relabel or reorder. Remove surrounding slide text, "
                "numbers, arrows, connectors, card borders and neighboring objects unless "
                "the cell contract explicitly marks inseparable brand content. Do not add "
                "grid lines, cell labels, shadows crossing cells or watermarks. Basic slide "
                "structures visible in a reference crop are context only: never attach an "
                "arrow, connector, card edge, divider, or nearby label to the isolated asset. "
                "For brand-locked cells, preserve only the explicitly named inseparable text "
                "as artwork; do not translate, paraphrase, or invent it.\n\n"
                f"Cell contract:\n{contracts}\n"
            ),
            encoding="utf-8",
        )
        sheet_record = {
            "sheet_id": sheet_id,
            "path": reference_path.relative_to(page_dir).as_posix(),
            "prompt": prompt_path.relative_to(page_dir).as_posix(),
            "size_px": list(sheet.size),
            "grid": {"cols": cols, "rows": rows, "adaptive": True},
            "alpha_mode": alpha_mode,
            "key_background": key_background,
            "asset_count": len(cells),
            "cells": cells,
            "sha256": sha256_file(reference_path),
        }
        sheets.append(sheet_record)
        jobs.append(
            {
                "job_id": sheet_id,
                "sheet_id": sheet_id,
                "status": "prepared",
                "reference": sheet_record["path"],
                "prompt": sheet_record["prompt"],
                "output": generated_path.relative_to(page_dir).as_posix(),
                "alpha_mode": alpha_mode,
                "key_background": key_background,
                "asset_ids": [cell["asset_id"] for cell in cells],
            }
        )

    write_json(
        page_dir / "reference-asset-sheets.json",
        {
            "schema_version": 1,
            "workflow": "adaptive-safe-slot-keyed-reference",
            "temporary_reference_only": True,
            "source": source_path.name,
            "source_sha256": sha256_file(source_path),
            "element_map": map_path.name,
            "element_map_sha256": sha256_file(map_path),
            "max_assets_per_sheet": MAX_ASSETS_PER_SHEET,
            "max_complexity_points": MAX_COMPLEXITY_POINTS,
            "asset_count": len(generated),
            "sheets": sheets,
        },
    )
    write_json(
        page_dir / "imagegen-jobs.json",
        {"schema_version": 1, "mode": "adaptive-safe-slot-keyed", "jobs": jobs},
    )
    print(f"assets={len(generated)} sheets={len(sheets)} page_dir={page_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
