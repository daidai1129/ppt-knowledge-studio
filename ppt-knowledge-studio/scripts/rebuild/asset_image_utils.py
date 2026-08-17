#!/usr/bin/env python3
"""Key-background removal, component isolation, normalization, and asset QA."""

from __future__ import annotations

import math
import re
from collections import deque
from pathlib import Path
from statistics import median

from PIL import Image, ImageDraw, ImageFilter, ImageFont


def remove_connected_background(
    image: Image.Image,
    expected_background: tuple[int, int, int] = (255, 255, 255),
    tolerance: float = 52.0,
    seal_radius: int = 1,
) -> tuple[Image.Image, dict]:
    """Remove border-connected key color while sealing tiny foreground gaps."""

    rgb = image.convert("RGB")
    width, height = rgb.size
    pixels = rgb.load()
    samples: list[tuple[int, int, int]] = []
    step = max(1, min(width, height) // 250)
    for x in range(0, width, step):
        samples.extend((pixels[x, 0], pixels[x, height - 1]))
    for y in range(0, height, step):
        samples.extend((pixels[0, y], pixels[width - 1, y]))

    def distance(left: tuple[int, int, int], right: tuple[int, int, int]) -> float:
        return math.sqrt(sum((a - b) ** 2 for a, b in zip(left, right)))

    close = [color for color in samples if distance(color, expected_background) <= 96]
    sample_pool = close or samples or [expected_background]
    background = tuple(
        int(round(median(color[channel] for color in sample_pool)))
        for channel in range(3)
    )
    background_like = bytearray(
        1 if distance(color, background) <= tolerance else 0
        for color in rgb.getdata()
    )
    foreground = Image.new("L", (width, height), 0)
    foreground.putdata([0 if value else 255 for value in background_like])
    if seal_radius > 0:
        foreground = foreground.filter(ImageFilter.MaxFilter(seal_radius * 2 + 1))
    sealed_foreground = bytes(foreground.getdata())

    visited = bytearray(width * height)
    queue: deque[int] = deque()

    def seed(x: int, y: int) -> None:
        index = y * width + x
        if visited[index]:
            return
        if background_like[index] and not sealed_foreground[index]:
            visited[index] = 1
            queue.append(index)

    for x in range(width):
        seed(x, 0)
        seed(x, height - 1)
    for y in range(1, height - 1):
        seed(0, y)
        seed(width - 1, y)
    while queue:
        index = queue.popleft()
        x, y = index % width, index // width
        if x:
            seed(x - 1, y)
        if x + 1 < width:
            seed(x + 1, y)
        if y:
            seed(x, y - 1)
        if y + 1 < height:
            seed(x, y + 1)

    rgba = rgb.convert("RGBA")
    alpha = Image.new("L", (width, height), 255)
    alpha.putdata([0 if value else 255 for value in visited])
    rgba.putalpha(alpha)
    removed = sum(1 for value in visited if value)
    return rgba, {
        "expected_background": list(expected_background),
        "sampled_background": list(background),
        "tolerance": tolerance,
        "seal_radius": seal_radius,
        "removed_ratio": removed / max(1, width * height),
    }


def parse_hex_color(value: str, default: tuple[int, int, int] = (255, 255, 255)) -> tuple[int, int, int]:
    text = str(value or "").strip().lstrip("#")
    if len(text) == 6:
        try:
            return tuple(int(text[index : index + 2], 16) for index in (0, 2, 4))
        except ValueError:
            pass
    return default


def _component_gap(left: tuple[int, int, int, int], right: tuple[int, int, int, int]) -> float:
    dx = max(0, left[0] - right[2], right[0] - left[2])
    dy = max(0, left[1] - right[3], right[1] - left[3])
    return math.hypot(dx, dy)


def _union_box(boxes: list[tuple[int, int, int, int]]) -> tuple[int, int, int, int]:
    return (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )


def isolate_primary_component_cluster(
    image: Image.Image,
    target_aspect: float,
    threshold: int = 16,
) -> tuple[Image.Image, dict]:
    """Keep the centered semantic object and discard remote cross-cell fragments."""

    rgba = image.convert("RGBA")
    width, height = rgba.size
    alpha = rgba.getchannel("A")
    values = bytes(alpha.getdata())
    visited = bytearray(width * height)
    components: list[dict] = []
    neighbors = ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1))

    for start, value in enumerate(values):
        if value < threshold or visited[start]:
            continue
        visited[start] = 1
        queue: deque[int] = deque([start])
        pixels_in_component: list[int] = []
        min_x = max_x = start % width
        min_y = max_y = start // width
        sum_x = 0
        sum_y = 0
        while queue:
            index = queue.popleft()
            x, y = index % width, index // width
            pixels_in_component.append(index)
            sum_x += x
            sum_y += y
            min_x = min(min_x, x)
            max_x = max(max_x, x)
            min_y = min(min_y, y)
            max_y = max(max_y, y)
            for step_x, step_y in neighbors:
                nx, ny = x + step_x, y + step_y
                if nx < 0 or ny < 0 or nx >= width or ny >= height:
                    continue
                neighbor = ny * width + nx
                if visited[neighbor] or values[neighbor] < threshold:
                    continue
                visited[neighbor] = 1
                queue.append(neighbor)
        area = len(pixels_in_component)
        box = (min_x, min_y, max_x + 1, max_y + 1)
        components.append(
            {
                "pixels": pixels_in_component,
                "area": area,
                "box": box,
                "centroid": (sum_x / area, sum_y / area),
                "touches_edge": min_x == 0 or min_y == 0 or max_x == width - 1 or max_y == height - 1,
            }
        )

    if not components:
        return rgba, {
            "component_count": 0,
            "kept_component_count": 0,
            "discarded_component_count": 0,
            "center_offset_ratio": None,
        }

    center_x, center_y = width / 2.0, height / 2.0
    diagonal = max(1.0, math.hypot(width, height))

    def anchor_score(component: dict) -> float:
        box = component["box"]
        box_aspect = max(1e-6, (box[2] - box[0]) / max(1, box[3] - box[1]))
        aspect_penalty = abs(math.log(max(1e-6, box_aspect / max(1e-6, target_aspect))))
        cx, cy = component["centroid"]
        center_penalty = math.hypot(cx - center_x, cy - center_y) / diagonal
        edge_penalty = 1.0 if component["touches_edge"] else 0.0
        return math.log1p(component["area"]) - center_penalty * 2.2 - aspect_penalty * 0.35 - edge_penalty * 0.8

    anchor = max(components, key=anchor_score)
    selected = [anchor]
    selected_ids = {id(anchor)}
    union = anchor["box"]
    gap_limit = max(8.0, min(width, height) * 0.08)
    changed = True
    while changed:
        changed = False
        for component in components:
            if id(component) in selected_ids:
                continue
            gap = _component_gap(component["box"], union)
            cx, cy = component["centroid"]
            center_distance = math.hypot(cx - anchor["centroid"][0], cy - anchor["centroid"][1])
            meaningful_satellite = component["area"] >= max(8, anchor["area"] * 0.025)
            remote_edge_fragment = component["touches_edge"] and component["area"] < anchor["area"] * 0.25
            if not remote_edge_fragment and (
                gap <= gap_limit
                or (meaningful_satellite and center_distance <= diagonal * 0.30)
            ):
                selected.append(component)
                selected_ids.add(id(component))
                union = _union_box([part["box"] for part in selected])
                changed = True

    selected_mask = bytearray(width * height)
    for component in selected:
        for index in component["pixels"]:
            selected_mask[index] = 255
    mask = Image.new("L", (width, height), 0)
    mask.putdata(selected_mask)
    mask = mask.filter(ImageFilter.MaxFilter(3))
    original_alpha = rgba.getchannel("A")
    rgba.putalpha(Image.composite(original_alpha, Image.new("L", rgba.size, 0), mask))

    selected_box = rgba.getchannel("A").getbbox()
    if selected_box:
        object_center_x = (selected_box[0] + selected_box[2]) / 2.0
        object_center_y = (selected_box[1] + selected_box[3]) / 2.0
        center_offset = math.hypot(object_center_x - center_x, object_center_y - center_y) / diagonal
    else:
        center_offset = None
    return rgba, {
        "component_count": len(components),
        "kept_component_count": len(selected),
        "discarded_component_count": len(components) - len(selected),
        "center_offset_ratio": center_offset,
        "selected_box_px": list(selected_box) if selected_box else None,
    }


def normalize_asset_canvas(
    image: Image.Image,
    target_box_px: list[float],
    fill_ratio: float = 0.93,
    long_edge: int = 512,
) -> tuple[Image.Image, dict]:
    """Center a tight asset on a transparent canvas matching the PPT target aspect."""

    rgba = image.convert("RGBA")
    bbox = rgba.getchannel("A").getbbox()
    if bbox is None:
        return rgba, {"normalized": False, "reason": "empty-alpha"}
    target_width = max(1.0, float(target_box_px[2]))
    target_height = max(1.0, float(target_box_px[3]))
    target_aspect = target_width / target_height
    if target_aspect >= 1.0:
        canvas_width = long_edge
        canvas_height = max(16, round(long_edge / target_aspect))
    else:
        canvas_height = long_edge
        canvas_width = max(16, round(long_edge * target_aspect))

    tight = rgba.crop(bbox)
    max_width = max(1, round(canvas_width * fill_ratio))
    max_height = max(1, round(canvas_height * fill_ratio))
    scale = min(max_width / tight.width, max_height / tight.height)
    resized = tight.resize(
        (max(1, round(tight.width * scale)), max(1, round(tight.height * scale))),
        Image.Resampling.LANCZOS,
    )
    canvas = Image.new("RGBA", (canvas_width, canvas_height), (0, 0, 0, 0))
    offset = ((canvas_width - resized.width) // 2, (canvas_height - resized.height) // 2)
    canvas.alpha_composite(resized, offset)
    normalized_bbox = canvas.getchannel("A").getbbox()
    occupancy = (
        (normalized_bbox[2] - normalized_bbox[0]) * (normalized_bbox[3] - normalized_bbox[1])
        / max(1, canvas_width * canvas_height)
        if normalized_bbox
        else 0.0
    )
    return canvas, {
        "normalized": True,
        "source_bbox_px": list(bbox),
        "canvas_size_px": [canvas_width, canvas_height],
        "target_aspect": target_aspect,
        "fill_ratio": fill_ratio,
        "foreground_occupancy": occupancy,
    }


def safe_filename(asset_id: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_.-]+", "_", asset_id.strip()).strip("._-")
    return (clean or "asset") + ".png"


def checkerboard(size: tuple[int, int], block: int = 10) -> Image.Image:
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    for y in range(0, size[1], block):
        for x in range(0, size[0], block):
            if (x // block + y // block) % 2:
                draw.rectangle(
                    (x, y, x + block - 1, y + block - 1),
                    fill="#d8d8d8",
                )
    return image


def make_qa_sheet(outputs: list[dict], qa_path: Path) -> None:
    thumb, gap, label_h = 132, 10, 24
    height = max(
        thumb + label_h + gap * 2,
        (thumb + label_h + gap) * len(outputs) + gap,
    )
    qa = Image.new("RGB", (thumb * 3 + gap * 4, height), "white")
    draw = ImageDraw.Draw(qa)
    try:
        font = ImageFont.truetype("arial.ttf", 12)
    except OSError:
        font = ImageFont.load_default()
    backgrounds = (
        Image.new("RGB", (thumb, thumb), "white"),
        checkerboard((thumb, thumb)),
        Image.new("RGB", (thumb, thumb), "#083b5d"),
    )
    for index, item in enumerate(outputs):
        y = gap + index * (thumb + label_h + gap)
        asset = Image.open(item["output_path"]).convert("RGBA")
        preview = asset.copy()
        preview.thumbnail((thumb - 12, thumb - 12), Image.Resampling.LANCZOS)
        for column, background in enumerate(backgrounds):
            tile = background.convert("RGBA")
            tile.alpha_composite(
                preview,
                ((thumb - preview.width) // 2, (thumb - preview.height) // 2),
            )
            x = gap + column * (thumb + gap)
            qa.paste(tile.convert("RGB"), (x, y))
            draw.rectangle((x, y, x + thumb, y + thumb), outline="#57bfd0")
        draw.text((gap, y + thumb + 4), str(item["id"]), fill="#073a5d", font=font)
    qa_path.parent.mkdir(parents=True, exist_ok=True)
    qa.save(qa_path)
