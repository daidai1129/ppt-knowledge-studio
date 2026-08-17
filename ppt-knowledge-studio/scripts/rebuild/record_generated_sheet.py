#!/usr/bin/env python3
"""Copy one image-generation result into its prepared sheet job."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from page_contract import read_json, sha256_file, write_json


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("page_dir")
    parser.add_argument("sheet_id")
    parser.add_argument("image")
    args = parser.parse_args()

    page_dir = Path(args.page_dir).expanduser().resolve()
    source = Path(args.image).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    jobs_path = page_dir / "imagegen-jobs.json"
    payload = read_json(jobs_path)
    matches = [
        job
        for job in payload.get("jobs", [])
        if isinstance(job, dict) and str(job.get("sheet_id")) == args.sheet_id
    ]
    if len(matches) != 1:
        raise ValueError(f"expected one job for sheet_id={args.sheet_id!r}")
    job = matches[0]
    target = page_dir / str(job["output"])
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    job["status"] = "generated"
    job["output_sha256"] = sha256_file(target)
    write_json(jobs_path, payload)
    print(f"recorded {args.sheet_id}: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
