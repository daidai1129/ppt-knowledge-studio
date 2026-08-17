#!/usr/bin/env python3
"""Validate and apply reviewed knowledge claims to editable page text elements."""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
REBUILD_DIR = SCRIPT_DIR / "rebuild"
sys.path.insert(0, str(REBUILD_DIR))

from page_contract import elements, read_json, validate_map, write_json  # noqa: E402


ALLOWED_CLAIM_TYPES = {"fact", "inference", "proposal"}
APPROVED_REVIEW_STATUSES = {"reviewed", "approved"}


def print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def safe_page_dir(project_dir: Path, relative: str) -> Path:
    candidate = (project_dir / relative).resolve()
    try:
        candidate.relative_to(project_dir)
    except ValueError as exc:
        raise ValueError(f"page_dir escapes project root: {relative}") from exc
    return candidate


def load_inputs(project_dir: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    project = read_json(project_dir / "studio_project.json")
    binding = read_json(project_dir / "content_binding.json")
    evidence = read_json(project_dir / "knowledge" / "evidence_pack.json")
    return project, binding, evidence


def validate_binding(project_dir: Path) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    errors: list[str] = []
    warnings: list[str] = []
    page_reports: list[dict[str, Any]] = []
    mutated_maps: dict[str, dict[str, Any]] = {}
    try:
        project, binding, evidence_pack = load_inputs(project_dir)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        return {
            "passed": False,
            "errors": [str(exc)],
            "warnings": [],
            "pages": [],
        }, {}

    if project.get("mode") != "knowledge-rebuild":
        errors.append("studio_project.json mode must be knowledge-rebuild")
    if binding.get("mode") != "knowledge-rebuild":
        errors.append("content_binding.json mode must be knowledge-rebuild")
    if evidence_pack.get("status") not in APPROVED_REVIEW_STATUSES:
        errors.append("evidence_pack.json must have status reviewed or approved")

    evidence_items = {
        str(item.get("evidence_id")): item
        for item in evidence_pack.get("evidence", [])
        if isinstance(item, dict) and item.get("evidence_id")
    }
    pages = binding.get("pages")
    if not isinstance(pages, list) or not pages:
        errors.append("content_binding.json requires a non-empty pages array")
        pages = []

    seen_targets: set[tuple[str, str]] = set()
    for page_index, page in enumerate(pages, start=1):
        if not isinstance(page, dict):
            errors.append(f"pages[{page_index}] must be an object")
            continue
        relative = str(page.get("page_dir") or "").strip()
        if not relative:
            errors.append(f"pages[{page_index}] is missing page_dir")
            continue
        try:
            page_dir = safe_page_dir(project_dir, relative)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        map_path = page_dir / "page_element_map.json"
        if not map_path.is_file():
            errors.append(f"missing page map: {map_path}")
            continue
        page_map = read_json(map_path)
        mutated = deepcopy(page_map)
        by_id = {str(item.get("id")): item for item in elements(mutated) if item.get("id")}
        bindings = page.get("bindings")
        if not isinstance(bindings, list) or not bindings:
            errors.append(f"{relative}: bindings must be a non-empty array")
            continue
        applied_count = 0
        page_evidence_ids: list[str] = []
        for binding_index, item in enumerate(bindings, start=1):
            label = f"{relative}.bindings[{binding_index}]"
            if not isinstance(item, dict):
                errors.append(f"{label} must be an object")
                continue
            element_id = str(item.get("element_id") or "").strip()
            target_key = (relative, element_id)
            if not element_id:
                errors.append(f"{label}: missing element_id")
                continue
            if target_key in seen_targets:
                errors.append(f"{label}: duplicate target {element_id}")
                continue
            seen_targets.add(target_key)
            target = by_id.get(element_id)
            if not target:
                errors.append(f"{label}: target element does not exist")
                continue
            if target.get("kind") != "text" or target.get("decision") != "source-text-only":
                errors.append(f"{label}: target must be a source-text-only text element")
                continue
            replacement = str(item.get("replacement_text") or "")
            if not replacement.strip():
                errors.append(f"{label}: replacement_text is empty")
                continue
            if any(char in replacement for char in ("\n", "\r", "\v", "\f", "\u2028", "\u2029")):
                errors.append(f"{label}: replacement_text must remain one visible line")
                continue
            claim_type = str(item.get("claim_type") or "").strip()
            if claim_type not in ALLOWED_CLAIM_TYPES:
                errors.append(f"{label}: unsupported claim_type {claim_type!r}")
                continue
            evidence_ids = [str(value) for value in item.get("evidence_ids", []) if str(value).strip()]
            source_ids = [str(value) for value in item.get("source_ids", []) if str(value).strip()]
            if claim_type in {"fact", "inference"} and not evidence_ids:
                errors.append(f"{label}: {claim_type} requires evidence_ids")
            if claim_type in {"fact", "inference"} and not source_ids:
                errors.append(f"{label}: {claim_type} requires source_ids")
            for evidence_id in evidence_ids:
                evidence_item = evidence_items.get(evidence_id)
                if not evidence_item:
                    errors.append(f"{label}: unknown evidence_id {evidence_id}")
                    continue
                if evidence_item.get("review_status") not in APPROVED_REVIEW_STATUSES:
                    errors.append(f"{label}: evidence {evidence_id} is not reviewed")
                if evidence_item.get("claim_type") == "discarded":
                    errors.append(f"{label}: evidence {evidence_id} is discarded")
                evidence_source = str(evidence_item.get("source_id") or "")
                if source_ids and evidence_source not in source_ids:
                    errors.append(
                        f"{label}: evidence {evidence_id} source_id is absent from source_ids"
                    )
                page_evidence_ids.append(evidence_id)
            target["text"] = replacement
            target["knowledge_binding"] = {
                "claim_type": claim_type,
                "evidence_ids": evidence_ids,
                "source_ids": source_ids,
            }
            if "font_size_px" in item:
                target["font_size_px"] = item["font_size_px"]
            applied_count += 1

        map_errors, map_warnings = validate_map(mutated)
        errors.extend(f"{relative}: {value}" for value in map_errors)
        warnings.extend(f"{relative}: {value}" for value in map_warnings)
        mutated_maps[relative] = mutated
        page_reports.append(
            {
                "page_dir": relative,
                "binding_count": applied_count,
                "evidence_ids": sorted(set(page_evidence_ids)),
                "map_errors": map_errors,
                "map_warnings": map_warnings,
            }
        )

    report = {
        "schema_version": 1,
        "passed": not errors,
        "errors": errors,
        "warnings": warnings,
        "pages": page_reports,
    }
    return report, mutated_maps


def source_lines(
    page: dict[str, Any],
    evidence_items: dict[str, dict[str, Any]],
) -> list[str]:
    evidence_ids: list[str] = []
    for binding in page.get("bindings", []):
        if isinstance(binding, dict):
            evidence_ids.extend(str(value) for value in binding.get("evidence_ids", []))
    lines: list[str] = []
    seen: set[str] = set()
    for evidence_id in evidence_ids:
        item = evidence_items.get(evidence_id)
        if not item:
            continue
        source_id = str(item.get("source_id") or "")
        title = str(item.get("source_title") or source_id)
        location = str(item.get("location") or "").strip()
        key = f"{source_id}|{location}"
        if key in seen:
            continue
        seen.add(key)
        location_text = f"，位置：{location}" if location else ""
        lines.append(
            f"- 《{title}》{location_text}；source_id: {source_id}；evidence_id: {evidence_id}。"
        )
    return lines


def command_validate(project_dir: Path) -> int:
    report, _ = validate_binding(project_dir)
    write_json(project_dir / "content-binding-validation.json", report)
    print_json(report)
    return 0 if report["passed"] else 1


def command_apply(project_dir: Path) -> int:
    report, mutated_maps = validate_binding(project_dir)
    if not report["passed"]:
        write_json(project_dir / "content-binding-validation.json", report)
        print_json(report)
        return 1
    _, binding, evidence_pack = load_inputs(project_dir)
    evidence_items = {
        str(item.get("evidence_id")): item
        for item in evidence_pack.get("evidence", [])
        if isinstance(item, dict) and item.get("evidence_id")
    }
    pages_by_relative = {
        str(page.get("page_dir")): page
        for page in binding.get("pages", [])
        if isinstance(page, dict)
    }
    for relative, payload in mutated_maps.items():
        page_dir = safe_page_dir(project_dir, relative)
        map_path = page_dir / "page_element_map.json"
        backup = page_dir / "page_element_map.pre-content-binding.json"
        if not backup.is_file():
            shutil.copy2(map_path, backup)
        write_json(map_path, payload)
        page = pages_by_relative[relative]
        talk_track = str(page.get("speaker_notes") or "").strip()
        citations = source_lines(page, evidence_items)
        notes = talk_track
        if citations:
            notes = (notes + "\n\n" if notes else "") + "[Sources]\n" + "\n".join(citations)
        (page_dir / "speaker-notes.txt").write_text(notes + "\n", encoding="utf-8")
    binding["status"] = "applied"
    write_json(project_dir / "content_binding.json", binding)
    report["applied"] = True
    write_json(project_dir / "content-binding-validation.json", report)
    print_json(report)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("validate", "apply"))
    parser.add_argument("project_dir")
    args = parser.parse_args()
    project_dir = Path(args.project_dir).expanduser().resolve()
    if args.action == "apply":
        return command_apply(project_dir)
    return command_validate(project_dir)


if __name__ == "__main__":
    raise SystemExit(main())
