#!/usr/bin/env python3
"""Create a fresh page directory and an empty generic page element map."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from PIL import Image

from page_contract import sha256_file, write_json


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("page_dir")
    args = parser.parse_args()

    source = Path(args.source).expanduser().resolve()
    page_dir = Path(args.page_dir).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    page_dir.mkdir(parents=True, exist_ok=True)
    target = page_dir / "source.png"
    with Image.open(source) as image:
        rgb = image.convert("RGB")
        rgb.save(target)
        width, height = rgb.size

    payload = {
        "schema_version": 3,
        "source": "source.png",
        "source_sha256": sha256_file(target),
        "canvas_px": [width, height],
        "font_defaults": {
            "cjk": "Microsoft YaHei",
            "latin": "Arial",
        },
        "elements": [],
    }
    write_json(page_dir / "page_element_map.json", payload)
    print(
        f"page_dir={page_dir} canvas={width}x{height} "
        f"map={page_dir / 'page_element_map.json'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
