#!/usr/bin/env python3
"""Configure and diagnose the knowledge-ppt Alibaba Bailian connection."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import stat
from typing import Dict

from knowledge_providers.bailian import (
    BailianKnowledgeProvider,
    KNOWLEDGE_ENV_FIELDS,
    knowledge_env_path,
    load_knowledge_env,
)


def _parse_env(path: Path) -> Dict[str, str]:
    if not path.exists():
        return {}
    values: Dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip() in KNOWLEDGE_ENV_FIELDS:
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _quote(value: str) -> str:
    if not value:
        return ""
    if any(ch.isspace() for ch in value) or "#" in value or '"' in value:
        return json.dumps(value)
    return value


def _write_env(path: Path, values: Dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# knowledge-ppt private Alibaba Bailian configuration",
        "# Never add this file to a repository or deck project.",
    ]
    for key in KNOWLEDGE_ENV_FIELDS:
        value = values.get(key, "")
        if value:
            lines.append(f"{key}={_quote(value)}")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    try:
        path.chmod(stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def _mask(value: str) -> str:
    if not value:
        return "<unset>"
    if len(value) <= 8:
        return "****"
    return f"{value[:4]}...{value[-4:]}"


def _config(args: argparse.Namespace) -> int:
    path = knowledge_env_path()
    values = _parse_env(path)
    updates = {
        "DASHSCOPE_API_KEY": args.api_key,
        "BAILIAN_WORKSPACE_ID": args.workspace_id,
        "BAILIAN_KNOWLEDGE_AGENT_ID": args.service_id,
        "BAILIAN_KNOWLEDGE_BASE_URL": args.base_url,
    }
    for key, value in updates.items():
        if value is not None:
            value = value.strip()
            if value:
                values[key] = value
            else:
                values.pop(key, None)
    _write_env(path, values)
    print(f"Wrote {path}")
    print(f"DASHSCOPE_API_KEY={_mask(values.get('DASHSCOPE_API_KEY', ''))}")
    print(f"BAILIAN_WORKSPACE_ID={values.get('BAILIAN_WORKSPACE_ID') or '<unset>'}")
    print(f"BAILIAN_KNOWLEDGE_AGENT_ID={values.get('BAILIAN_KNOWLEDGE_AGENT_ID') or '<unset>'}")
    print(f"BAILIAN_KNOWLEDGE_BASE_URL={values.get('BAILIAN_KNOWLEDGE_BASE_URL') or '<default>'}")
    return 0


def _doctor(args: argparse.Namespace) -> int:
    load_knowledge_env()
    path = knowledge_env_path()
    api_key = os.getenv("DASHSCOPE_API_KEY", "")
    workspace = os.getenv("BAILIAN_WORKSPACE_ID", "")
    service = os.getenv("BAILIAN_KNOWLEDGE_AGENT_ID", "")
    print(f"knowledge env: {path} ({'exists' if path.exists() else 'missing'})")
    print(f"DASHSCOPE_API_KEY={_mask(api_key)}")
    print(f"BAILIAN_WORKSPACE_ID={workspace or '<unset>'}")
    print(f"BAILIAN_KNOWLEDGE_AGENT_ID={service or '<unset>'}")
    if not all((api_key, workspace, service)):
        return 1
    provider = BailianKnowledgeProvider(timeout=args.timeout, max_attempts=args.max_attempts)
    print(f"endpoint={provider.endpoint}")
    if not args.check_api:
        return 0
    hits = provider.search(args.query, query_id="doctor")
    print(f"api check: ok ({len(hits)} hit(s))")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    config = subparsers.add_parser("config", help="Write private Bailian knowledge configuration")
    config.add_argument("--api-key")
    config.add_argument("--workspace-id")
    config.add_argument("--service-id", help="Published Bailian Knowledge Search service agent_id")
    config.add_argument("--base-url", help="Optional full workspace base URL override")
    config.set_defaults(func=_config)

    doctor = subparsers.add_parser("doctor", help="Check configuration and optional API access")
    doctor.add_argument("--check-api", action="store_true")
    doctor.add_argument("--query", default="测试知识库连接")
    doctor.add_argument("--timeout", type=float, default=60.0)
    doctor.add_argument("--max-attempts", type=int, default=3)
    doctor.set_defaults(func=_doctor)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
