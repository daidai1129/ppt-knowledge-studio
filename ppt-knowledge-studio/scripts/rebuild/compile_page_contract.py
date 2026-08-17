#!/usr/bin/env python3
"""Compile one reviewed page map into overlay, inventory, and asset-sheet jobs."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from page_contract import (
    canvas_px,
    decision_counts,
    elements,
    read_json,
    validate_map,
    write_json,
)


def run(script: Path, *args: str) -> int:
    process = subprocess.run(
        [sys.executable, str(script), *args],
        check=False,
    )
    return process.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("page_dir")
    args = parser.parse_args()

    page_dir = Path(args.page_dir).expanduser().resolve()
    script_dir = Path(__file__).resolve().parent
    map_path = page_dir / "page_element_map.json"
    payload = read_json(map_path)
    errors, warnings = validate_map(payload)
    write_json(
        page_dir / "page-element-map-validation.json",
        {
            "schema_version": 1,
            "completed": True,
            "passed": not errors,
            "advisory_only": True,
            "element_count": len(elements(payload)),
            "decision_counts": decision_counts(elements(payload)),
            "errors": errors,
            "warnings": warnings,
            "next_action": (
                "Continue to generation"
                if not errors
                else "Repair the listed map fields, rerun this command, and continue the page task"
            ),
        },
    )
    run(script_dir / "render_element_map_overlay.py", str(page_dir))
    if errors:
        print(
            f"contract needs repair: errors={len(errors)} warnings={len(warnings)} "
            f"report={page_dir / 'page-element-map-validation.json'}"
        )
        return 0
    width, height = canvas_px(payload)
    page_elements = elements(payload)
    generated_items = [
        item
        for item in page_elements
        if item.get("decision") == "generated-asset-sheet-png"
    ]
    write_json(
        page_dir / "source-coverage-audit.json",
        {
            "schema_version": 1,
            "advisory_only": True,
            "review_required": True,
            "review_instruction": (
                "Compare source.png and page-element-map-overlay.png once. Count every "
                "real icon, logo, cover, photo, illustration, scientific figure, device, "
                "complex chart, badge, and texture from top-left to bottom-right. Each "
                "must appear exactly once in generated_asset_ids."
            ),
            "element_count": len(page_elements),
            "decision_counts": decision_counts(page_elements),
            "text_ids": [
                str(item.get("id"))
                for item in page_elements
                if item.get("decision") == "source-text-only"
            ],
            "basic_structure_ids": [
                str(item.get("id"))
                for item in page_elements
                if item.get("decision") == "editable-ppt-shape"
            ],
            "generated_asset_ids": [
                str(item.get("id")) for item in generated_items
            ],
            "generated_asset_roles": {
                str(item.get("id")): str(item.get("visual_role", "unclassified"))
                for item in generated_items
            },
            "advisories": (
                [
                    "No generated assets are recorded. This is valid only if source.png "
                    "contains no real icon, logo, cover, photo, illustration, scientific "
                    "figure, device, complex chart, badge, or texture."
                ]
                if not generated_items
                else []
            ),
        },
    )
    write_json(
        page_dir / "full_asset_inventory.json",
        {
            "schema_version": 2,
            "source": payload.get("source", "source.png"),
            "canvas_px": [width, height],
            "derived_from": map_path.name,
            "items": page_elements,
        },
    )
    run(script_dir / "prepare_asset_sheets.py", str(page_dir))
    print(
        f"compiled page contract: elements={len(page_elements)} "
        f"warnings={len(warnings)} page_dir={page_dir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
