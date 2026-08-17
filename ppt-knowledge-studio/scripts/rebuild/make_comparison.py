#!/usr/bin/env python3
"""Create a source-versus-rendered side-by-side PNG."""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a side-by-side visual comparison")
    parser.add_argument("--source", required=True)
    parser.add_argument("--rendered", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    left = Image.open(args.source).convert("RGB")
    right = Image.open(args.rendered).convert("RGB")
    target_height = max(left.height, right.height)
    if left.height != target_height:
        left = left.resize((round(left.width * target_height / left.height), target_height))
    if right.height != target_height:
        right = right.resize((round(right.width * target_height / right.height), target_height))
    header = 42
    canvas = Image.new("RGB", (left.width + right.width, target_height + header), "white")
    canvas.paste(left, (0, header))
    canvas.paste(right, (left.width, header))
    draw = ImageDraw.Draw(canvas)
    draw.text((14, 12), "SOURCE", fill="#111827")
    draw.text((left.width + 14, 12), "PPT RENDER", fill="#111827")
    output = Path(args.out)
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output)
    print(output.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

