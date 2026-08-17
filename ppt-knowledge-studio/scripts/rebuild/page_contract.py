#!/usr/bin/env python3
"""Shared helpers for the page-element-map workflow."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Iterable


ALLOWED_DECISIONS = {
    "source-text-only",
    "editable-ppt-shape",
    "generated-asset-sheet-png",
    "intentional-omit",
}
ALLOWED_KINDS = {"text", "shape", "line", "path", "image", "omit"}
SHAPE_ROLES = {
    "background",
    "card",
    "border",
    "band",
    "divider",
    "connector",
    "arrow",
    "table",
    "simple-chart",
    "basic-decoration",
    "container",
}
IMAGE_ROLES = {
    "icon",
    "logo",
    "badge",
    "cover",
    "photo",
    "illustration",
    "scientific-figure",
    "device",
    "complex-chart",
    "texture",
}
TEXT_POLICIES = {"none", "native-overlay", "brand-locked"}
DASH_TYPES = {
    "solid",
    "dash",
    "dashDot",
    "lgDash",
    "lgDashDot",
    "lgDashDotDot",
    "sysDash",
    "sysDot",
}


def read_json(path: str | Path) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return value


def write_json(path: str | Path, payload: dict[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def elements(payload: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("elements", "items", "inventory"):
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    return []


def canvas_px(payload: dict[str, Any]) -> tuple[int, int]:
    raw = payload.get("canvas_px")
    if not isinstance(raw, list) or len(raw) != 2:
        raise ValueError("page_element_map.json requires canvas_px=[width,height]")
    width, height = int(raw[0]), int(raw[1])
    if width <= 0 or height <= 0:
        raise ValueError("canvas dimensions must be positive")
    return width, height


def box_px(item: dict[str, Any]) -> list[float] | None:
    raw = item.get("box_px")
    if not isinstance(raw, list) or len(raw) != 4:
        return None
    try:
        return [float(value) for value in raw]
    except (TypeError, ValueError):
        return None


def points_px(item: dict[str, Any]) -> list[float] | None:
    raw = item.get("points_px")
    if not isinstance(raw, list) or len(raw) != 4:
        return None
    try:
        return [float(value) for value in raw]
    except (TypeError, ValueError):
        return None


def path_command_points(item: dict[str, Any]) -> list[tuple[float, float]] | None:
    commands = item.get("path_commands_px")
    if not isinstance(commands, list) or len(commands) < 2:
        return None
    points: list[tuple[float, float]] = []
    saw_move = False
    for command in commands:
        if not isinstance(command, dict):
            return None
        if "move_to" in command:
            raw = command["move_to"]
            expected = 2
            saw_move = True
        elif "line_to" in command:
            raw = command["line_to"]
            expected = 2
        elif "quadratic_to" in command:
            raw = command["quadratic_to"]
            expected = 4
        elif "cubic_to" in command:
            raw = command["cubic_to"]
            expected = 6
        elif command.get("close") is True:
            continue
        else:
            return None
        if not isinstance(raw, list) or len(raw) != expected:
            return None
        try:
            values = [float(value) for value in raw]
        except (TypeError, ValueError):
            return None
        points.extend(zip(values[0::2], values[1::2]))
    return points if saw_move and points else None


def contains_cjk(value: str) -> bool:
    return bool(re.search(r"[\u3400-\u9fff]", value))


def estimated_text_width_px(value: str, size_px: float) -> float:
    """Conservative one-line width estimate used to catch merged text blocks."""
    units = 0.0
    for char in value:
        if re.match(r"[\u3400-\u9fff\u3000-\u303f\uff00-\uffef]", char):
            units += 1.0
        elif char.isspace():
            units += 0.32
        elif char.isupper() or char.isdigit():
            units += 0.62
        elif char.islower():
            units += 0.54
        else:
            units += 0.5
    return units * float(size_px)


def default_font(value: str, payload: dict[str, Any]) -> str:
    defaults = payload.get("font_defaults")
    if not isinstance(defaults, dict):
        defaults = {}
    if contains_cjk(value):
        return str(defaults.get("cjk") or "Microsoft YaHei")
    return str(defaults.get("latin") or "Arial")


def sorted_elements(payload: dict[str, Any]) -> list[dict[str, Any]]:
    indexed = list(enumerate(elements(payload)))
    indexed.sort(
        key=lambda pair: (
            int(pair[1].get("z_index", 0)),
            int(pair[1].get("reading_order", pair[0])),
            pair[0],
        )
    )
    return [item for _, item in indexed]


def validate_map(payload: dict[str, Any]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        width, height = canvas_px(payload)
    except ValueError as exc:
        return [str(exc)], warnings

    seen: set[str] = set()
    page_elements = elements(payload)
    if not page_elements:
        errors.append("page element map contains no elements")
        return errors, warnings

    text_count = 0
    generated_count = 0
    for index, item in enumerate(page_elements):
        item_id = str(item.get("id", "")).strip()
        label = item_id or f"element[{index}]"
        if not item_id:
            errors.append(f"{label}: missing id")
        elif item_id in seen:
            errors.append(f"{label}: duplicate id")
        elif not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", item_id):
            errors.append(
                f"{label}: id must use ASCII letters, digits, underscore, dot, or hyphen"
            )
        else:
            seen.add(item_id)

        decision = str(item.get("decision", "")).strip()
        kind = str(item.get("kind", "")).strip()
        if decision not in ALLOWED_DECISIONS:
            errors.append(f"{label}: unsupported decision {decision!r}")
        if kind not in ALLOWED_KINDS:
            errors.append(f"{label}: unsupported kind {kind!r}")

        if decision == "source-text-only":
            text_count += 1
            text = str(item.get("text", ""))
            if kind != "text":
                errors.append(f"{label}: source-text-only requires kind=text")
            if not text:
                errors.append(f"{label}: empty text")
            if any(
                separator in text
                for separator in ("\n", "\r", "\v", "\f", "\u2028", "\u2029")
            ):
                errors.append(f"{label}: each visible line must be a separate element")
            size_value = item.get("font_size_px")
            if not isinstance(size_value, (int, float)):
                errors.append(f"{label}: missing font_size_px")
            else:
                text_box = box_px(item)
                if text_box is not None:
                    _, _, text_width, text_height = text_box
                    size_px = float(size_value)
                    if text_height >= 8 and size_px / text_height < 0.80:
                        warnings.append(
                            f"{label}: font_size_px is only "
                            f"{size_px / text_height:.2f} of the one-line box height; "
                            "recheck the source because this text may render undersized"
                        )
                    if text_height > size_px * 2.05:
                        errors.append(
                            f"{label}: text box is taller than one visible line; "
                            "split the source rows into separate text elements"
                        )
                    estimated_width = estimated_text_width_px(text, size_px)
                    if text_width > 0 and estimated_width > text_width * 1.35:
                        errors.append(
                            f"{label}: text is too wide for a no-wrap line box "
                            f"(estimated={estimated_width:.1f}px, box={text_width:.1f}px); "
                            "split visually wrapped rows or repair box_px/font_size_px"
                        )
            paragraph_id = item.get("paragraph_id")
            line_index = item.get("line_index")
            if paragraph_id is not None and not str(paragraph_id).strip():
                errors.append(f"{label}: paragraph_id must not be empty")
            if line_index is not None and (
                not isinstance(line_index, int)
                or isinstance(line_index, bool)
                or line_index < 1
            ):
                errors.append(f"{label}: line_index must be a positive integer")
        elif decision == "generated-asset-sheet-png":
            generated_count += 1
            if kind != "image":
                errors.append(f"{label}: generated asset requires kind=image")
            if not str(item.get("description", "")).strip():
                warnings.append(f"{label}: description is empty")
            visual_role = str(item.get("visual_role", "")).strip()
            if visual_role not in IMAGE_ROLES:
                warnings.append(
                    f"{label}: image requires visual_role from {sorted(IMAGE_ROLES)}"
                )
            text_policy = str(item.get("text_policy", "none")).strip().lower()
            if text_policy not in TEXT_POLICIES:
                errors.append(
                    f"{label}: unsupported text_policy {text_policy!r}"
                )
            elif text_policy == "brand-locked":
                if not str(item.get("brand_text", "")).strip():
                    errors.append(f"{label}: brand-locked requires brand_text")
                if not str(item.get("brand_lock_reason", "")).strip():
                    errors.append(
                        f"{label}: brand-locked requires brand_lock_reason"
                    )
            alpha_mode = str(item.get("alpha_mode", "auto")).strip().lower()
            if alpha_mode not in {"auto", "white-key", "preserve-white"}:
                errors.append(
                    f"{label}: unsupported alpha_mode {alpha_mode!r}"
                )
        elif decision == "editable-ppt-shape":
            if kind not in {"shape", "line", "path"}:
                errors.append(
                    f"{label}: editable-ppt-shape requires kind=shape, line, or path"
                )
            semantic_role = str(item.get("semantic_role", "")).strip()
            if semantic_role not in SHAPE_ROLES:
                warnings.append(
                    f"{label}: editable shape requires semantic_role from "
                    f"{sorted(SHAPE_ROLES)}; real icons belong in generated assets"
                )
        elif decision == "intentional-omit":
            if kind != "omit":
                errors.append(f"{label}: intentional-omit requires kind=omit")
            if not str(item.get("reason", "")).strip():
                errors.append(f"{label}: intentional-omit requires a reason")

        if kind == "line":
            points = points_px(item)
            if points is None:
                errors.append(f"{label}: line requires points_px=[x1,y1,x2,y2]")
            else:
                x1, y1, x2, y2 = points
                if min(x1, x2) < -1 or max(x1, x2) > width + 1:
                    warnings.append(f"{label}: line extends outside canvas horizontally")
                if min(y1, y2) < -1 or max(y1, y2) > height + 1:
                    warnings.append(f"{label}: line extends outside canvas vertically")
        if kind in {"shape", "line", "path"} and "dash" in item:
            dash = str(item.get("dash", "")).strip()
            if dash not in DASH_TYPES:
                errors.append(
                    f"{label}: unsupported dash {dash!r}; expected one of "
                    f"{sorted(DASH_TYPES)}"
                )
        if kind == "path":
            box = box_px(item)
            if box is None:
                errors.append(f"{label}: path requires box_px=[x,y,width,height]")
            else:
                x, y, box_width, box_height = box
                if box_width <= 0 or box_height <= 0:
                    errors.append(f"{label}: path box width and height must be positive")
                if (
                    x < -1
                    or y < -1
                    or x + box_width > width + 1
                    or y + box_height > height + 1
                ):
                    warnings.append(f"{label}: path box extends outside canvas")
            path_points = path_command_points(item)
            if path_points is None:
                errors.append(
                    f"{label}: path requires move_to plus line_to, quadratic_to, or cubic_to commands"
                )
            else:
                for point_x, point_y in path_points:
                    if point_x < -1 or point_x > width + 1:
                        warnings.append(f"{label}: path point extends outside canvas horizontally")
                        break
                for point_x, point_y in path_points:
                    if point_y < -1 or point_y > height + 1:
                        warnings.append(f"{label}: path point extends outside canvas vertically")
                        break
        elif kind not in {"line", "omit"}:
            box = box_px(item)
            if box is None:
                errors.append(f"{label}: requires box_px=[x,y,width,height]")
            else:
                x, y, box_width, box_height = box
                if box_width <= 0 or box_height <= 0:
                    errors.append(f"{label}: box width and height must be positive")
                if x < -1 or y < -1 or x + box_width > width + 1 or y + box_height > height + 1:
                    warnings.append(f"{label}: box extends outside canvas")

    if text_count == 0:
        warnings.append("no editable text was recorded")
    if generated_count == 0:
        warnings.append(
            "no generated assets were recorded; confirm the page truly contains only text and basic geometry"
        )
    return errors, warnings


def decision_counts(items: Iterable[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        key = str(item.get("decision", "unknown"))
        counts[key] = counts.get(key, 0) + 1
    return counts
