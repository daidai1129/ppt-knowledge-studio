#!/usr/bin/env python3
"""Normalize and deduplicate retrieval results into a reviewable evidence pack."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Dict, Iterable, List


def _die(message: str) -> None:
    print(f"Error: {message}", file=sys.stderr)
    raise SystemExit(1)


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        _die(f"Retrieval results not found: {path}")
    values = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            _die(f"Invalid JSONL at line {line_number}: {exc}")
        if not isinstance(value, dict):
            _die(f"JSONL line {line_number} must be an object.")
        values.append(value)
    return values


def _merge_unique(values: Iterable[Any]) -> List[Any]:
    result = []
    for value in values:
        if value not in result:
            result.append(value)
    return result


def _deduplicate(records: List[Dict[str, Any]], min_score: float) -> List[Dict[str, Any]]:
    grouped: Dict[str, Dict[str, Any]] = {}
    for record in records:
        try:
            score = float(record.get("score") or 0.0)
        except (TypeError, ValueError):
            score = 0.0
        if score < min_score:
            continue
        text = str(record.get("text") or "").strip()
        if not text:
            continue
        key = str(record.get("chunk_id") or "").strip()
        if not key:
            key = "chunk_" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]
        if key not in grouped:
            grouped[key] = dict(record)
            grouped[key]["chunk_id"] = key
            grouped[key]["query_ids"] = []
            grouped[key]["queries"] = []
            grouped[key]["purposes"] = []
            grouped[key]["slide_numbers"] = []
        item = grouped[key]
        if score > float(item.get("score") or 0.0):
            item["score"] = score
        item["query_ids"] = _merge_unique(item["query_ids"] + [record.get("query_id")])
        item["queries"] = _merge_unique(item["queries"] + [record.get("query")])
        item["purposes"] = _merge_unique(item["purposes"] + [record.get("purpose")])
        item["slide_numbers"] = sorted(set(item["slide_numbers"] + list(record.get("slide_numbers") or [])))
    return sorted(grouped.values(), key=lambda item: float(item.get("score") or 0.0), reverse=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", required=True, help="retrieval_results.jsonl")
    parser.add_argument("--out-dir", required=True, help="Deck project directory")
    parser.add_argument("--min-score", type=float, default=0.0)
    parser.add_argument("--max-evidence", type=int, default=100)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    if args.max_evidence < 1:
        _die("--max-evidence must be >= 1")

    records = _read_jsonl(Path(args.results).expanduser().resolve())
    evidence_records = _deduplicate(records, args.min_score)[: args.max_evidence]
    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    pack_path = out_dir / "evidence_pack.json"
    sources_path = out_dir / "source_manifest.json"
    if not args.force and (pack_path.exists() or sources_path.exists()):
        _die("Evidence outputs already exist; use --force to replace them.")

    evidence = []
    sources: Dict[str, Dict[str, Any]] = {}
    for index, record in enumerate(evidence_records, start=1):
        source_id = str(record.get("source_id") or record.get("chunk_id"))
        sources.setdefault(source_id, {
            "source_id": source_id,
            "title": record.get("title"),
            "document_name": record.get("document_name"),
            "provider": record.get("provider"),
            "raw_metadata": record.get("raw_metadata") or {},
        })
        evidence.append({
            "evidence_id": f"ev_{index:03d}",
            "statement": record.get("text"),
            "score": record.get("score"),
            "source_id": source_id,
            "chunk_id": record.get("chunk_id"),
            "source_title": record.get("title"),
            "location": record.get("location") or "",
            "query_ids": [value for value in record.get("query_ids", []) if value],
            "slide_numbers": record.get("slide_numbers") or [],
            "claim_type": "fact_candidate",
            "review_status": "unreviewed",
        })

    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    pack = {
        "status": "requires_agent_review",
        "generated_at": generated_at,
        "evidence_count": len(evidence),
        "evidence": evidence,
        "conflicts": [],
        "gaps": [],
        "review_contract": {
            "must_review_before_outline": True,
            "allowed_claim_types": ["fact", "inference", "proposal", "discarded"],
            "rule": "Do not use unreviewed evidence in a final outline or slide job.",
        },
    }
    manifest = {"generated_at": generated_at, "sources": list(sources.values())}
    pack_path.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sources_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(evidence)} evidence item(s) to {pack_path}")
    print(f"Wrote {len(sources)} source(s) to {sources_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
