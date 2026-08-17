#!/usr/bin/env python3
"""Validate the pixel-PPT object contract and generated-asset coverage."""

from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image

from page_contract import sha256_file


def read_json(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def inventory_items(payload: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("items", "assets", "inventory"):
        value = payload.get(key)
        if isinstance(value, list):
            return value
    raise ValueError("inventory must contain items, assets, or inventory array")


def object_box(item: dict[str, Any]) -> list[float] | None:
    for key in ("requested_box_px", "box_px"):
        value = item.get(key)
        if isinstance(value, list) and len(value) == 4:
            return [float(part) for part in value]
    return None


def inventory_box(item: dict[str, Any]) -> list[float] | None:
    value = item.get("box_px")
    if isinstance(value, list) and len(value) == 4:
        return [float(part) for part in value]
    return None


def box_delta(left: list[float], right: list[float]) -> float:
    return max(abs(a - b) for a, b in zip(left, right))


def visual_metrics(source_path: Path, rendered_path: Path) -> dict[str, Any]:
    source = Image.open(source_path).convert("RGB")
    rendered = Image.open(rendered_path).convert("RGB").resize(source.size)
    try:
        import numpy as np

        left = np.asarray(source, dtype=np.float32)
        right = np.asarray(rendered, dtype=np.float32)
        metrics: dict[str, Any] = {
            "mae": float(np.abs(left - right).mean()),
            "changed_ratio": float(
                (np.abs(left - right).max(axis=2) >= 24).mean()
            ),
        }
        try:
            from skimage.metrics import structural_similarity

            metrics["ssim"] = float(
                structural_similarity(
                    left.astype("uint8"),
                    right.astype("uint8"),
                    channel_axis=2,
                    data_range=255,
                )
            )
        except Exception as exc:
            metrics["ssim_unavailable"] = str(exc)
        return metrics
    except Exception as exc:
        return {"unavailable": str(exc)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a pixel-built PPTX and inventory coverage")
    parser.add_argument("--pptx", required=True)
    parser.add_argument("--objects", required=True)
    parser.add_argument("--inventory", required=True)
    parser.add_argument("--asset-manifest")
    parser.add_argument("--jobs")
    parser.add_argument("--source")
    parser.add_argument("--rendered")
    parser.add_argument("--report", required=True)
    parser.add_argument("--strict", action="store_true", help="Exit nonzero for contract errors")
    args = parser.parse_args()

    errors: list[str] = []
    warnings: list[str] = []
    pptx = Path(args.pptx)
    if not pptx.is_file():
        errors.append(f"missing pptx: {pptx}")
    elif not zipfile.is_zipfile(pptx):
        errors.append(f"invalid pptx package: {pptx}")
    else:
        with zipfile.ZipFile(pptx) as package:
            slides = [n for n in package.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml")]
            if not slides:
                errors.append("pptx contains no slides")

    objects_payload = read_json(args.objects)
    objects = objects_payload.get("objects", [])
    if not objects:
        errors.append("page_objects.json contains no objects")
    scoped_ids = {
        (str(item.get("page_id", "")), str(item.get("id", "")))
        for item in objects
    }
    if len(scoped_ids) != len(objects):
        errors.append("page object ids are not unique within a page")

    for item in objects:
        object_id = str(item.get("id"))
        if item.get("kind") == "text":
            if not item.get("text"):
                errors.append(f"{object_id}: empty text object")
            if "\n" in str(item.get("text", "")) or "\r" in str(item.get("text", "")):
                errors.append(f"{object_id}: text must be one visible line")
            if item.get("margins_px") != [0, 0, 0, 0]:
                errors.append(f"{object_id}: text margins must be zero")
            if item.get("word_wrap") is not False:
                errors.append(f"{object_id}: word wrapping must be disabled")
            if item.get("baseline_y_px") is None or item.get("size_px") is None:
                errors.append(f"{object_id}: missing baseline_y_px or size_px")
        elif item.get("kind") == "image":
            path = Path(str(item.get("path", "")))
            lowered = path.name.lower()
            if lowered in {"source.png", "whole_slide.png", "full_page.png", "page_raster.png"}:
                errors.append(f"{object_id}: forbidden full-page/source raster image")
            if not path.is_file():
                errors.append(f"{object_id}: missing image file {path}")

    inventory = inventory_items(read_json(args.inventory))
    inventory_ids = {
        str(item.get("id", "")).strip()
        for item in inventory
        if str(item.get("id", "")).strip()
    }
    allowed = {
        "editable-ppt-shape",
        "generated-asset-sheet-png",
        "source-text-only",
        "intentional-omit",
    }
    generated_ids: set[str] = set()
    mapped_object_ids: set[str] = set()
    for item in inventory:
        item_id = str(item.get("id", "")).strip()
        decision = item.get("decision") or item.get("classification")
        if not item_id:
            errors.append("inventory item missing id")
            continue
        if decision not in allowed:
            errors.append(f"{item_id}: unsupported decision {decision!r}")
            continue
        if decision == "intentional-omit":
            if not str(item.get("reason", "")).strip():
                errors.append(f"{item_id}: intentional-omit requires a reason")
            continue
        if decision == "generated-asset-sheet-png":
            generated_ids.add(item_id)
            matches = [
                obj
                for obj in objects
                if obj.get("kind") == "image"
                and (obj.get("asset_id") == item_id or obj.get("id") == item_id)
            ]
        elif decision == "editable-ppt-shape":
            matches = [
                obj for obj in objects if obj.get("id") == item_id and obj.get("kind") in {"shape", "line"}
            ]
        else:
            matches = [obj for obj in objects if obj.get("id") == item_id and obj.get("kind") == "text"]
        if not matches:
            errors.append(f"{item_id}: inventory item is missing from page objects")
        else:
            mapped_object_ids.update(str(match.get("id", "")) for match in matches)
            source_box = inventory_box(item)
            for match in matches:
                target_box = object_box(match)
                if source_box is not None and target_box is not None:
                    delta = box_delta(source_box, target_box)
                    if delta > 2.0:
                        warnings.append(
                            f"{item_id}: final object box differs from element map by {delta:.1f}px"
                        )

    background_ids = {
        str(item.get("id", ""))
        for item in objects
        if item.get("kind") == "shape"
        and str(item.get("id", "")).endswith("_background")
    }
    extra_object_ids = sorted(
        str(item.get("id", ""))
        for item in objects
        if str(item.get("id", ""))
        and str(item.get("id", "")) not in inventory_ids
        and str(item.get("id", "")) not in background_ids
    )
    if extra_object_ids:
        errors.append(
            "page objects missing from the authoritative element map: "
            f"{extra_object_ids}"
        )

    expected_text_ids = {
        str(item.get("id"))
        for item in inventory
        if (item.get("decision") or item.get("classification")) == "source-text-only"
    }
    actual_text_ids = {
        str(item.get("id"))
        for item in objects
        if item.get("kind") == "text"
    }
    if expected_text_ids != actual_text_ids:
        missing = sorted(expected_text_ids - actual_text_ids)
        extra = sorted(actual_text_ids - expected_text_ids)
        if missing:
            errors.append(f"editable text missing from PPT: {missing}")
        if extra:
            errors.append(f"PPT text missing from element map: {extra}")

    if args.asset_manifest:
        manifest = read_json(args.asset_manifest)
        manifest_items = [
            item
            for item in manifest.get("assets", [])
            if isinstance(item, dict) and item.get("id")
        ]
        manifest_ids = {
            str(item.get("id"))
            for item in manifest_items
        }
        missing_manifest = sorted(generated_ids - manifest_ids)
        if missing_manifest:
            errors.append(f"generated assets missing from asset manifest: {missing_manifest}")
        extra_manifest = sorted(manifest_ids - generated_ids)
        if extra_manifest:
            errors.append(f"asset manifest contains unplanned assets: {extra_manifest}")
        invisible = sorted(
            str(item.get("id"))
            for item in manifest_items
            if str(item.get("id")) in generated_ids and not item.get("visible")
        )
        if invisible:
            errors.append(f"generated assets are transparent placeholders: {invisible}")
        changed_after_slice: list[str] = []
        manifest_root = Path(args.asset_manifest).resolve().parent
        for item in manifest_items:
            item_id = str(item.get("id"))
            expected_hash = str(item.get("sha256") or "")
            asset_path = manifest_root / str(item.get("path") or "")
            if (
                item_id in generated_ids
                and expected_hash
                and (not asset_path.is_file() or sha256_file(asset_path) != expected_hash)
            ):
                changed_after_slice.append(item_id)
        if changed_after_slice:
            errors.append(
                "generated assets changed after deterministic slicing: "
                f"{sorted(changed_after_slice)}"
            )
    elif generated_ids:
        warnings.append("generated assets exist but --asset-manifest was not supplied")

    job_statuses: dict[str, str] = {}
    if args.jobs:
        jobs_path = Path(args.jobs)
        if jobs_path.is_file():
            jobs_payload = read_json(jobs_path)
            for job in jobs_payload.get("jobs", []):
                if not isinstance(job, dict):
                    continue
                job_id = str(job.get("job_id") or job.get("sheet_id") or "unknown")
                status = str(job.get("status") or "unknown")
                job_statuses[job_id] = status
                if status not in {"processed", "processed_with_warnings"}:
                    warnings.append(
                        f"{job_id}: generated asset job is {status!r}, not processed"
                    )
        elif generated_ids:
            warnings.append(f"imagegen jobs file is missing: {jobs_path}")
    elif generated_ids:
        warnings.append("generated assets exist but --jobs was not supplied")

    metrics = None
    if args.source and args.rendered:
        source_path = Path(args.source)
        rendered_path = Path(args.rendered)
        if source_path.is_file() and rendered_path.is_file():
            metrics = visual_metrics(source_path, rendered_path)
            if isinstance(metrics.get("ssim"), float) and metrics["ssim"] < 0.80:
                warnings.append(
                    f"visual similarity is advisory-low: SSIM={metrics['ssim']:.4f}"
                )
        else:
            warnings.append("visual comparison paths are missing")

    report = {
        "schema_version": 1,
        "passed": not errors,
        "quality_passed": not errors and not warnings,
        "advisory_delivery": True,
        "pptx": str(pptx.resolve()),
        "counts": objects_payload.get("counts", {}),
        "inventory_count": len(inventory),
        "object_count": len(objects),
        "mapped_object_count": len(mapped_object_ids),
        "imagegen_job_statuses": job_statuses,
        "visual_metrics": metrics,
        "errors": errors,
        "warnings": warnings,
    }
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"passed={report['passed']} quality_passed={report['quality_passed']} "
        f"errors={len(errors)} warnings={len(warnings)} report={report_path.resolve()}"
    )
    return 1 if args.strict and errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
