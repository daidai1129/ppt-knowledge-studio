#!/usr/bin/env python3
"""Deterministically orchestrate contract, image-sheet, slicing, and PPT build steps."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from page_contract import elements, read_json, sha256_file, write_json


def run(script_dir: Path, script: str, *args: str) -> int:
    return subprocess.run(
        [sys.executable, str(script_dir / script), *map(str, args)],
        check=False,
    ).returncode


def jobs_payload(page_dir: Path) -> dict[str, Any]:
    path = page_dir / "imagegen-jobs.json"
    return read_json(path) if path.is_file() else {"jobs": []}


def jobs(page_dir: Path) -> list[dict[str, Any]]:
    return [
        item
        for item in jobs_payload(page_dir).get("jobs", [])
        if isinstance(item, dict)
    ]


def pending_jobs(page_dir: Path) -> list[dict[str, Any]]:
    return [item for item in jobs(page_dir) if item.get("status") == "prepared"]


def generated_jobs(page_dir: Path) -> list[dict[str, Any]]:
    return [item for item in jobs(page_dir) if item.get("status") == "generated"]


def asset_integrity(page_dir: Path) -> dict[str, Any]:
    map_path = page_dir / "page_element_map.json"
    manifest_path = page_dir / "asset_sheet_manifest.json"
    if not map_path.is_file():
        return {"planned_ids": [], "missing_ids": [], "invisible_ids": [], "hash_mismatches": []}
    planned_ids = {
        str(item.get("id"))
        for item in elements(read_json(map_path))
        if item.get("decision") == "generated-asset-sheet-png" and item.get("id")
    }
    manifest_items = []
    if manifest_path.is_file():
        manifest_items = [
            item
            for item in read_json(manifest_path).get("assets", [])
            if isinstance(item, dict) and item.get("id")
        ]
    by_id = {str(item["id"]): item for item in manifest_items}
    missing_ids = sorted(planned_ids - set(by_id))
    invisible_ids = sorted(
        asset_id
        for asset_id in planned_ids & set(by_id)
        if not by_id[asset_id].get("visible")
    )
    hash_mismatches: list[str] = []
    for asset_id in sorted(planned_ids & set(by_id)):
        item = by_id[asset_id]
        expected = str(item.get("sha256") or "")
        asset_path = page_dir / str(item.get("path") or "")
        if expected and (not asset_path.is_file() or sha256_file(asset_path) != expected):
            hash_mismatches.append(asset_id)
    return {
        "planned_ids": sorted(planned_ids),
        "missing_ids": missing_ids,
        "invisible_ids": invisible_ids,
        "hash_mismatches": hash_mismatches,
    }


def state(page_dir: Path, unavailable_sheet_ids: list[str] | None = None) -> dict[str, Any]:
    validation_path = page_dir / "page-element-map-validation.json"
    contract = read_json(validation_path) if validation_path.is_file() else {}
    all_jobs = jobs(page_dir)
    pending = [str(item.get("sheet_id")) for item in all_jobs if item.get("status") == "prepared"]
    generated = [str(item.get("sheet_id")) for item in all_jobs if item.get("status") == "generated"]
    processed = [
        str(item.get("sheet_id"))
        for item in all_jobs
        if item.get("status") in {"processed", "processed_with_warnings"}
    ]
    integrity = asset_integrity(page_dir)
    pptx_exists = (page_dir / "page.pptx").is_file()
    build_validation_path = page_dir / "validation.json"
    build_validation = (
        read_json(build_validation_path) if build_validation_path.is_file() else {}
    )
    if not validation_path.is_file():
        phase, next_action = "map-uncompiled", "run compile"
    elif not contract.get("passed"):
        phase, next_action = "map-repair", "repair page_element_map.json, then run compile"
    elif pending:
        phase, next_action = "imagegen-pending", "run next-job, generate exactly that sheet, then run record"
    elif generated:
        phase, next_action = "slicing-pending", "run finish or record remaining prepared jobs"
    elif all_jobs and len(processed) == len(all_jobs) and not pptx_exists:
        phase, next_action = "ready-to-build", "run finish"
    elif not all_jobs and contract.get("passed") and not pptx_exists:
        phase, next_action = "ready-to-build", "run finish"
    elif pptx_exists:
        incomplete = bool(
            integrity["missing_ids"]
            or integrity["invisible_ids"]
            or integrity["hash_mismatches"]
            or unavailable_sheet_ids
            or build_validation.get("passed") is False
            or build_validation.get("quality_passed") is False
        )
        phase = "delivered-best-effort" if incomplete else "delivered"
        next_action = "deliver page.pptx with the recorded diagnostics"
    else:
        phase, next_action = "unknown", "inspect workflow-state.json"
    payload = {
        "schema_version": 1,
        "page_dir": str(page_dir),
        "phase": phase,
        "next_action": next_action,
        "contract_passed": bool(contract.get("passed")),
        "contract_errors": contract.get("errors", []),
        "job_counts": {
            "total": len(all_jobs),
            "prepared": len(pending),
            "generated": len(generated),
            "processed": len(processed),
        },
        "pending_sheet_ids": pending,
        "generated_sheet_ids": generated,
        "processed_sheet_ids": processed,
        "unavailable_sheet_ids": unavailable_sheet_ids or [],
        "asset_integrity": integrity,
        "build_validation": {
            "passed": build_validation.get("passed"),
            "quality_passed": build_validation.get("quality_passed"),
            "errors": build_validation.get("errors", []),
            "warnings": build_validation.get("warnings", []),
            "visual_metrics": build_validation.get("visual_metrics"),
        },
        "outputs": {
            "pptx": str(page_dir / "page.pptx") if pptx_exists else None,
            "rendered": str(page_dir / "rendered" / "slide_001.png")
            if (page_dir / "rendered" / "slide_001.png").is_file()
            else None,
            "validation": str(page_dir / "validation.json")
            if (page_dir / "validation.json").is_file()
            else None,
        },
    }
    write_json(page_dir / "workflow-state.json", payload)
    return payload


def print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def command_compile(page_dir: Path, script_dir: Path) -> int:
    code = run(script_dir, "compile_page_contract.py", str(page_dir))
    print_json(state(page_dir))
    return code


def command_next_job(page_dir: Path) -> int:
    pending = pending_jobs(page_dir)
    if not pending:
        print_json({"job": None, "message": "no prepared image-generation job remains", "workflow": state(page_dir)})
        return 0
    job = pending[0]
    reference = (page_dir / str(job["reference"])).resolve()
    prompt = (page_dir / str(job["prompt"])).resolve()
    print_json(
        {
            "job": {
                "sheet_id": str(job["sheet_id"]),
                "reference_image": str(reference),
                "prompt_file": str(prompt),
                "prompt_text": prompt.read_text(encoding="utf-8"),
                "expected_output": str((page_dir / str(job["output"])).resolve()),
            },
            "instruction": (
                "Call image generation once with reference_image and prompt_text. "
                "Then run workflow_controller.py record <page-dir> <generated-image>. "
                "Do not supply or guess a sheet id."
            ),
        }
    )
    return 0


def command_record(page_dir: Path, script_dir: Path, image: Path) -> int:
    pending = pending_jobs(page_dir)
    if not pending:
        print_json({"recorded": False, "message": "no prepared job is waiting", "workflow": state(page_dir)})
        return 0
    sheet_id = str(pending[0]["sheet_id"])
    code = run(script_dir, "record_generated_sheet.py", str(page_dir), sheet_id, str(image))
    if code:
        return code
    if not pending_jobs(page_dir):
        code = run(script_dir, "slice_asset_sheets.py", str(page_dir))
        if code:
            return code
    print_json({"recorded": True, "sheet_id": sheet_id, "workflow": state(page_dir)})
    return 0


def command_finish(page_dir: Path, script_dir: Path) -> int:
    unavailable = [str(item.get("sheet_id")) for item in pending_jobs(page_dir)]
    if pending_jobs(page_dir) or generated_jobs(page_dir) or not (page_dir / "asset_sheet_manifest.json").is_file():
        code = run(script_dir, "slice_asset_sheets.py", str(page_dir))
        if code:
            return code
    code = run(
        script_dir,
        "build_deck_from_maps.py",
        str(page_dir),
        "--out",
        str(page_dir / "page.pptx"),
        "--objects-out",
        str(page_dir / "page_objects.json"),
    )
    if code:
        return code
    code = run(
        script_dir,
        "render_pptx.py",
        str(page_dir / "page.pptx"),
        "--map",
        str(page_dir / "page_element_map.json"),
        "--out-dir",
        str(page_dir / "rendered"),
    )
    if code:
        return code
    rendered = page_dir / "rendered" / "slide_001.png"
    calibration_path = page_dir / "font-size-calibration.json"
    calibration_backup = page_dir / "page_element_map.pre-font-calibration.json"
    if calibration_backup.is_file():
        calibration = {"adjusted_count": 0, "status": "already-applied"}
    else:
        calibration_code = run(
            script_dir,
            "calibrate_text_sizes.py",
            str(page_dir),
        )
        calibration = (
            read_json(calibration_path)
            if calibration_code == 0 and calibration_path.is_file()
            else {"adjusted_count": 0, "status": "unavailable"}
        )
    if int(calibration.get("adjusted_count") or 0) > 0:
        initial_render_dir = page_dir / "rendered-initial"
        initial_render_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(rendered, initial_render_dir / "slide_001.png")
        code = run(
            script_dir,
            "build_deck_from_maps.py",
            str(page_dir),
            "--out",
            str(page_dir / "page.pptx"),
            "--objects-out",
            str(page_dir / "page_objects.json"),
        )
        if code:
            return code
        code = run(
            script_dir,
            "render_pptx.py",
            str(page_dir / "page.pptx"),
            "--map",
            str(page_dir / "page_element_map.json"),
            "--out-dir",
            str(page_dir / "rendered"),
        )
        if code:
            return code
    run(
        script_dir,
        "make_comparison.py",
        "--source",
        str(page_dir / "source.png"),
        "--rendered",
        str(rendered),
        "--out",
        str(page_dir / "comparison.png"),
    )
    run(
        script_dir,
        "validate_ppt_build.py",
        "--pptx",
        str(page_dir / "page.pptx"),
        "--objects",
        str(page_dir / "page_objects.json"),
        "--inventory",
        str(page_dir / "full_asset_inventory.json"),
        "--asset-manifest",
        str(page_dir / "asset_sheet_manifest.json"),
        "--jobs",
        str(page_dir / "imagegen-jobs.json"),
        "--source",
        str(page_dir / "source.png"),
        "--rendered",
        str(rendered),
        "--report",
        str(page_dir / "validation.json"),
    )
    print_json(state(page_dir, unavailable_sheet_ids=unavailable))
    return 0


def command_merge(
    page_dirs: list[Path],
    script_dir: Path,
    out: Path,
    objects_out: Path,
) -> int:
    out.parent.mkdir(parents=True, exist_ok=True)
    objects_out.parent.mkdir(parents=True, exist_ok=True)
    code = run(
        script_dir,
        "build_deck_from_maps.py",
        *[str(path) for path in page_dirs],
        "--out",
        str(out),
        "--objects-out",
        str(objects_out),
    )
    if code:
        return code
    rendered_dir = out.parent / "rendered-pages"
    code = run(
        script_dir,
        "render_pptx.py",
        str(out),
        "--out-dir",
        str(rendered_dir),
    )
    payload = {
        "schema_version": 1,
        "phase": "delivered" if code == 0 else "render-failed",
        "page_count": len(page_dirs),
        "page_dirs": [str(path) for path in page_dirs],
        "pptx": str(out),
        "objects": str(objects_out),
        "rendered_dir": str(rendered_dir),
    }
    write_json(out.parent / "workflow-state.json", payload)
    print_json(payload)
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("compile", "next-job", "status", "finish"):
        sub = subparsers.add_parser(name)
        sub.add_argument("page_dir")
    record = subparsers.add_parser("record")
    record.add_argument("page_dir")
    record.add_argument("generated_image")
    merge = subparsers.add_parser("merge")
    merge.add_argument("page_dirs", nargs="+")
    merge.add_argument("--out", required=True)
    merge.add_argument("--objects-out", required=True)
    args = parser.parse_args()
    script_dir = Path(__file__).resolve().parent
    if args.command == "merge":
        return command_merge(
            [Path(value).expanduser().resolve() for value in args.page_dirs],
            script_dir,
            Path(args.out).expanduser().resolve(),
            Path(args.objects_out).expanduser().resolve(),
        )
    page_dir = Path(args.page_dir).expanduser().resolve()
    if args.command == "compile":
        return command_compile(page_dir, script_dir)
    if args.command == "next-job":
        return command_next_job(page_dir)
    if args.command == "record":
        return command_record(page_dir, script_dir, Path(args.generated_image).expanduser().resolve())
    if args.command == "finish":
        return command_finish(page_dir, script_dir)
    print_json(state(page_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
