#!/usr/bin/env python3
"""Run a structured query plan against a knowledge provider."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Dict, List

from knowledge_providers import create_knowledge_provider


def _die(message: str) -> None:
    print(f"Error: {message}", file=sys.stderr)
    raise SystemExit(1)


def _read_json(path: Path) -> Dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        _die(f"Knowledge request not found: {path}")
    except json.JSONDecodeError as exc:
        _die(f"Invalid JSON in {path}: {exc}")
    if not isinstance(value, dict):
        _die("Knowledge request must be a JSON object.")
    return value


def _query_plan(request: Dict[str, Any]) -> List[Dict[str, Any]]:
    queries = request.get("queries")
    if not isinstance(queries, list) or not queries:
        _die("Knowledge request must include a non-empty queries array.")
    normalized: List[Dict[str, Any]] = []
    seen = set()
    for index, entry in enumerate(queries, start=1):
        if isinstance(entry, str):
            entry = {"query": entry}
        if not isinstance(entry, dict):
            _die(f"Query {index} must be a string or object.")
        query = str(entry.get("query") or "").strip()
        if not query:
            _die(f"Query {index} is empty.")
        query_id = str(entry.get("query_id") or f"q_{index:02d}").strip()
        if query_id in seen:
            _die(f"Duplicate query_id: {query_id}")
        seen.add(query_id)
        slide_numbers = entry.get("slide_numbers") or []
        if not isinstance(slide_numbers, list):
            _die(f"Query {query_id}: slide_numbers must be an array.")
        try:
            slide_numbers = [int(value) for value in slide_numbers]
        except (TypeError, ValueError):
            _die(f"Query {query_id}: slide_numbers must contain integers.")
        normalized.append({
            "query_id": query_id,
            "query": query,
            "purpose": str(entry.get("purpose") or "").strip(),
            "slide_numbers": slide_numbers,
            "images": entry.get("images") or [],
        })
    return normalized


def _write_template(path: Path) -> None:
    template = {
        "mode": "full_deck",
        "topic": "Example topic",
        "audience": "Decision makers",
        "goal": "Build a sourced presentation from private knowledge.",
        "citation_policy": "speaker_notes",
        "queries": [
            {
                "query_id": "q_01",
                "query": "What is the current situation and the strongest supporting evidence?",
                "purpose": "background and evidence",
                "slide_numbers": [2, 3],
            }
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(template, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", help="knowledge_request.json")
    parser.add_argument("--out-dir", help="Deck project directory")
    parser.add_argument("--provider", default="bailian")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--write-template")
    args = parser.parse_args()

    if args.write_template:
        _write_template(Path(args.write_template))
        return 0
    if not args.request or not args.out_dir:
        _die("Use --request and --out-dir, or --write-template.")

    request_path = Path(args.request).expanduser().resolve()
    request = _read_json(request_path)
    queries = _query_plan(request)
    if args.dry_run:
        print(json.dumps({"provider": args.provider, "queries": queries}, ensure_ascii=False, indent=2))
        return 0

    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "retrieval_results.jsonl"
    run_path = out_dir / "knowledge_run.json"
    if not args.force and (results_path.exists() or run_path.exists()):
        _die("Knowledge retrieval outputs already exist; use --force to replace them.")

    provider = create_knowledge_provider(args.provider)
    records: List[Dict[str, Any]] = []
    query_summaries = []
    for entry in queries:
        hits = provider.search(
            entry["query"],
            images=entry["images"],
            query_id=entry["query_id"],
            purpose=entry["purpose"],
            slide_numbers=entry["slide_numbers"],
        )
        records.extend(hit.to_dict() for hit in hits)
        query_summaries.append({
            "query_id": entry["query_id"],
            "query": entry["query"],
            "hit_count": len(hits),
        })

    results_body = "".join(
        json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n" for record in records
    )
    results_path.write_text(results_body, encoding="utf-8")
    run = {
        "status": "retrieved",
        "provider": args.provider,
        "request": str(request_path),
        "query_count": len(queries),
        "result_count": len(records),
        "queries": query_summaries,
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
    run_path.write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(records)} result(s) to {results_path}")
    print(f"Wrote retrieval state to {run_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
