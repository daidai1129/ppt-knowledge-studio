#!/usr/bin/env python3
"""Install the pinned PptxGenJS runtime when needed and compile page maps to PPTX."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path


def first_existing(candidates: list[str | Path | None]) -> str | None:
    for candidate in candidates:
        if not candidate:
            continue
        value = str(candidate)
        resolved = shutil.which(value) or (value if Path(value).is_file() else None)
        if resolved:
            return resolved
    return None


def bundled_executable(*parts: str) -> Path:
    return (
        Path.home()
        / ".cache"
        / "codex-runtimes"
        / "codex-primary-runtime"
        / "dependencies"
        / Path(*parts)
    )


def ensure_runtime(skill_root: Path) -> tuple[str, Path]:
    node = first_existing(
        [
            os.environ.get("NODE"),
            "node",
            bundled_executable("node", "bin", "node.exe"),
        ]
    )
    if not node:
        raise RuntimeError("Node.js was not found")

    package = skill_root / "node_modules" / "pptxgenjs" / "package.json"
    if package.is_file():
        return node, package

    pnpm = first_existing(
        [
            "pnpm",
            "pnpm.cmd",
            bundled_executable("bin", "fallback", "pnpm.cmd"),
        ]
    )
    npm = first_existing(["npm", "npm.cmd"])
    if pnpm:
        command = [
            pnpm,
            "install",
            "--dir",
            str(skill_root),
            "--prod",
            "--frozen-lockfile",
        ]
    elif npm:
        command = [npm, "install", "--prefix", str(skill_root), "--omit=dev"]
    else:
        raise RuntimeError("PptxGenJS is missing and neither pnpm nor npm was found")

    print("installing pinned PptxGenJS runtime once...", flush=True)
    subprocess.run(command, check=True)
    if not package.is_file():
        raise RuntimeError(f"dependency installation completed but {package} is missing")
    return node, package


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "pages",
        nargs="+",
        help="Page directories or ordered page_element_map.json files",
    )
    parser.add_argument("--out", required=True)
    parser.add_argument("--objects-out", required=True)
    parser.add_argument("--slide-width-in", type=float, default=13.333333)
    args = parser.parse_args()

    script_dir = Path(__file__).resolve().parent
    skill_root = script_dir.parents[1]
    node, package = ensure_runtime(skill_root)
    compiler = script_dir / "build_deck_from_maps.mjs"
    command = [
        node,
        str(compiler),
        *args.pages,
        "--out",
        args.out,
        "--objects-out",
        args.objects_out,
        "--slide-width-in",
        str(args.slide_width_in),
    ]
    process = subprocess.run(command, check=False)
    if process.returncode:
        return process.returncode
    print(
        json.dumps(
            {
                "backend": "pptxgenjs",
                "runtime": str(package),
                "pptx": str(Path(args.out).resolve()),
                "objects": str(Path(args.objects_out).resolve()),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
