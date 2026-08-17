#!/usr/bin/env python3
"""Split keyed sheets, isolate each object, and export normalized transparent PNGs."""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image

from asset_image_utils import (
    isolate_primary_component_cluster,
    make_qa_sheet,
    normalize_asset_canvas,
    parse_hex_color,
    remove_connected_background,
    safe_filename,
)
from page_contract import read_json, sha256_file, write_json


def alpha_bbox(image: Image.Image, threshold: int = 8):
    return image.getchannel("A").point(
        lambda value: 255 if value > threshold else 0
    ).getbbox()


def crop_with_padding(image: Image.Image, bbox, padding: int) -> Image.Image:
    left = max(0, bbox[0] - padding)
    top = max(0, bbox[1] - padding)
    right = min(image.width, bbox[2] + padding)
    bottom = min(image.height, bbox[3] + padding)
    return image.crop((left, top, right, bottom))


def visible_edge_ratio(image: Image.Image, threshold: int = 16) -> float:
    alpha = image.getchannel("A")
    width, height = alpha.size
    pixels = alpha.load()
    edges: list[int] = []
    for x in range(width):
        edges.extend((pixels[x, 0], pixels[x, height - 1]))
    for y in range(height):
        edges.extend((pixels[0, y], pixels[width - 1, y]))
    return sum(1 for value in edges if value >= threshold) / max(1, len(edges))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("page_dir")
    parser.add_argument("--index", default="reference-asset-sheets.json")
    parser.add_argument("--jobs", default="imagegen-jobs.json")
    parser.add_argument("--out-dir", default="assets")
    parser.add_argument("--padding", type=int, default=10)
    parser.add_argument("--white-tolerance", type=float, default=52.0)
    parser.add_argument("--fill-ratio", type=float, default=0.93)
    parser.add_argument("--seal-radius", type=int, default=1)
    args = parser.parse_args()

    page_dir = Path(args.page_dir).expanduser().resolve()
    index = read_json(page_dir / args.index)
    jobs_path = page_dir / args.jobs
    jobs_payload = read_json(jobs_path)
    jobs = {
        str(job.get("sheet_id")): job
        for job in jobs_payload.get("jobs", [])
        if isinstance(job, dict)
    }
    out_dir = page_dir / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[dict] = []
    warnings: list[str] = []

    for sheet in index.get("sheets", []):
        sheet_id = str(sheet.get("sheet_id"))
        key_background = str(sheet.get("key_background") or "#FFFFFF")
        expected_background = parse_hex_color(key_background)
        alpha_mode = str(sheet.get("alpha_mode") or "white-key")
        key_tolerance = (
            min(args.white_tolerance, 30.0)
            if alpha_mode == "preserve-white"
            else args.white_tolerance
        )
        job = jobs.get(sheet_id, {})
        generated_path = page_dir / str(job.get("output", ""))
        generated = (
            Image.open(generated_path).convert("RGB")
            if generated_path.is_file()
            else None
        )
        if generated is None:
            warnings.append(f"{sheet_id}: generated sheet missing; placeholders created")
        ref_width, ref_height = sheet.get("size_px") or [1, 1]
        sx = generated.width / float(ref_width) if generated else 1.0
        sy = generated.height / float(ref_height) if generated else 1.0
        sheet_warning_count = 0
        for cell in sheet.get("cells", []):
            asset_id = str(cell.get("asset_id"))
            target = out_dir / safe_filename(asset_id)
            if generated is not None:
                x, y, width, height = cell["cell_box_px"]
                crop_box = (
                    max(0, round(x * sx)),
                    max(0, round(y * sy)),
                    min(generated.width, round((x + width) * sx)),
                    min(generated.height, round((y + height) * sy)),
                )
                cell_image = generated.crop(crop_box)
                keyed, background_report = remove_connected_background(
                    cell_image,
                    expected_background=expected_background,
                    tolerance=key_tolerance,
                    seal_radius=max(0, args.seal_radius),
                )
                target_box = cell.get("target_box_px") or [0, 0, 1, 1]
                target_aspect = max(1e-6, float(target_box[2]) / max(1e-6, float(target_box[3])))
                raw_edge_ratio = visible_edge_ratio(keyed)
                isolated, component_report = isolate_primary_component_cluster(
                    keyed,
                    target_aspect=target_aspect,
                )
                bbox = alpha_bbox(isolated)
            else:
                crop_box = (0, 0, 0, 0)
                keyed = None
                bbox = None
                background_report = None
                component_report = None
                raw_edge_ratio = 0.0

            item_warnings: list[str] = []
            if keyed is None or bbox is None:
                source_box = cell.get("target_box_px") or [0, 0, 1, 1]
                asset = Image.new(
                    "RGBA",
                    (max(1, round(source_box[2])), max(1, round(source_box[3]))),
                    (0, 0, 0, 0),
                )
                visible = False
                item_warnings.append("no foreground found; transparent placeholder created")
            else:
                if raw_edge_ratio > 0.01:
                    item_warnings.append(
                        f"raw foreground touches cell edge ({raw_edge_ratio:.2%})"
                    )
                discarded = int(component_report.get("discarded_component_count", 0))
                if discarded:
                    item_warnings.append(
                        f"discarded {discarded} remote foreground component(s)"
                    )
                center_offset = component_report.get("center_offset_ratio")
                if isinstance(center_offset, (int, float)) and center_offset > 0.12:
                    item_warnings.append(
                        f"foreground was off-center in generated cell ({center_offset:.2%})"
                    )
                tight = crop_with_padding(isolated, bbox, args.padding)
                asset, normalization_report = normalize_asset_canvas(
                    tight,
                    cell.get("target_box_px") or [0, 0, tight.width, tight.height],
                    fill_ratio=min(0.98, max(0.75, args.fill_ratio)),
                )
                visible = True
            if keyed is None or bbox is None:
                normalization_report = None
            asset.save(target)
            for warning in item_warnings:
                warnings.append(f"{sheet_id}/{asset_id}: {warning}")
                sheet_warning_count += 1
            outputs.append(
                {
                    "id": asset_id,
                    "path": target.relative_to(page_dir).as_posix(),
                    "output_path": str(target),
                    "sheet_id": sheet_id,
                    "cell": cell.get("cell"),
                    "generated_cell_box_px": list(crop_box),
                    "target_box_px": cell.get("target_box_px"),
                    "alpha_mode": cell.get("alpha_mode") or alpha_mode,
                    "key_background": key_background,
                    "visible": visible,
                    "size_px": list(asset.size),
                    "sha256": sha256_file(target),
                    "background_removal": background_report,
                    "component_isolation": component_report,
                    "normalization": normalization_report,
                    "warnings": item_warnings,
                }
            )
        job["status"] = (
            "processed_with_warnings"
            if generated is None or sheet_warning_count
            else "processed"
        )
        job["warning_count"] = sheet_warning_count

    make_qa_sheet(outputs, page_dir / "assets-qa.png")
    manifest = {
        "schema_version": 1,
        "background": "adaptive-keyed",
        "assets": outputs,
    }
    write_json(page_dir / "asset_sheet_manifest.json", manifest)
    write_json(
        page_dir / "asset-slice-report.json",
        {
            "schema_version": 1,
            "completed": True,
            "asset_count": len(outputs),
            "visible_asset_count": sum(1 for item in outputs if item["visible"]),
            "warnings": warnings,
            "assets": outputs,
        },
    )
    write_json(jobs_path, jobs_payload)
    print(
        f"assets={len(outputs)} visible={sum(1 for item in outputs if item['visible'])} "
        f"warnings={len(warnings)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
