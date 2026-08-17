#!/usr/bin/env python3
"""Route and orchestrate PPT Knowledge Studio workflows."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, Iterable, Optional


SKILL_ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE_DIR = SKILL_ROOT / "scripts" / "knowledge"
REBUILD_DIR = SKILL_ROOT / "scripts" / "rebuild"
RUNTIME_HOME = Path(
    os.getenv("PPT_KNOWLEDGE_STUDIO_HOME", "~/.ppt-knowledge-studio")
).expanduser()
MODES = {"knowledge-generate", "image-rebuild", "knowledge-rebuild"}
REFERENCE_INPUT_KINDS = {"image", "scan", "image-pdf", "image-ppt"}
TEXT_SUFFIXES = {".json", ".jsonl", ".md", ".txt", ".yaml", ".yml"}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return value


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def run(command: list[str], *, env: Optional[dict[str, str]] = None) -> int:
    merged = os.environ.copy()
    merged["PYTHONUTF8"] = "1"
    merged["PPT_KNOWLEDGE_STUDIO_HOME"] = str(RUNTIME_HOME)
    if env:
        merged.update(env)
    return subprocess.run(command, check=False, env=merged).returncode


def infer_input_kind(source: Optional[str], requested: str) -> str:
    if requested != "auto":
        return requested
    if not source:
        return "brief"
    suffix = Path(source).suffix.lower()
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}:
        return "image"
    if suffix == ".pdf":
        return "image-pdf"
    if suffix in {".ppt", ".pptx"}:
        return "image-ppt"
    if suffix in {".md", ".txt", ".doc", ".docx", ".rtf"}:
        return "report"
    return "brief"


def choose_mode(
    *,
    source: Optional[str],
    input_kind: str,
    knowledge: str,
    editable: str,
) -> tuple[str, str]:
    kind = infer_input_kind(source, input_kind)
    if kind in REFERENCE_INPUT_KINDS:
        if knowledge == "on":
            return "knowledge-rebuild", kind
        return "image-rebuild", kind
    return "knowledge-generate", kind


def project_state(project_dir: Path) -> dict[str, Any]:
    spec_path = project_dir / "studio_project.json"
    if not spec_path.is_file():
        return {
            "schema_version": 1,
            "project_dir": str(project_dir),
            "phase": "uninitialized",
            "next_action": "run init",
        }
    spec = read_json(spec_path)
    mode = str(spec.get("mode") or "")
    knowledge_dir = project_dir / "knowledge"
    page_dirs = sorted(
        path.parent
        for path in (project_dir / "pages").glob("page_*/page_element_map.json")
    )
    final_pptx = sorted((project_dir / "final").glob("*.pptx"))
    evidence_path = knowledge_dir / "evidence_pack.json"
    evidence_reviewed = False
    if evidence_path.is_file():
        try:
            evidence_reviewed = str(read_json(evidence_path).get("status")) in {
                "reviewed",
                "approved",
            }
        except Exception:
            evidence_reviewed = False
    binding_report = project_dir / "content-binding-validation.json"
    binding_passed = False
    if binding_report.is_file():
        try:
            binding_passed = bool(read_json(binding_report).get("passed"))
        except Exception:
            binding_passed = False

    if final_pptx:
        phase, next_action = "delivered", "inspect and deliver the final PPTX"
    elif mode == "knowledge-generate" and not (knowledge_dir / "knowledge_request.json").is_file():
        phase, next_action = "needs-knowledge-request", "create knowledge/knowledge_request.json"
    elif mode == "knowledge-generate" and not evidence_reviewed:
        phase, next_action = "needs-retrieval-or-review", "retrieve and review evidence"
    elif mode == "knowledge-generate":
        phase, next_action = "ready-for-content-workflow", "confirm content, style, backend, and generate slides"
    elif mode == "image-rebuild" and not page_dirs:
        phase, next_action = "needs-page-preparation", "prepare source pages and fill page element maps"
    elif mode == "image-rebuild":
        phase, next_action = "ready-for-rebuild", "compile page contracts and finish editable pages"
    elif mode == "knowledge-rebuild" and not page_dirs:
        phase, next_action = "needs-page-preparation", "prepare source pages and fill page element maps"
    elif mode == "knowledge-rebuild" and not evidence_reviewed:
        phase, next_action = "needs-retrieval-or-review", "retrieve and review evidence"
    elif mode == "knowledge-rebuild" and not binding_passed:
        phase, next_action = "needs-content-binding", "validate and approve content_binding.json"
    else:
        phase, next_action = "ready-for-hybrid-rebuild", "apply bindings, compile pages, and finish"

    payload = {
        "schema_version": 1,
        "project_dir": str(project_dir),
        "mode": mode,
        "phase": phase,
        "next_action": next_action,
        "knowledge": {
            "request": (knowledge_dir / "knowledge_request.json").is_file(),
            "retrieval_results": (knowledge_dir / "retrieval_results.jsonl").is_file(),
            "evidence_pack": evidence_path.is_file(),
            "evidence_reviewed": evidence_reviewed,
            "source_manifest": (knowledge_dir / "source_manifest.json").is_file(),
        },
        "editable_pages": len(page_dirs),
        "binding_passed": binding_passed,
        "final_pptx": [str(path) for path in final_pptx],
        "updated_at": now_iso(),
    }
    write_json(project_dir / "workflow-state.json", payload)
    return payload


def command_route(args: argparse.Namespace) -> int:
    mode, kind = choose_mode(
        source=args.source,
        input_kind=args.input_kind,
        knowledge=args.knowledge,
        editable=args.editable,
    )
    print_json(
        {
            "mode": mode,
            "input_kind": kind,
            "knowledge_enabled": mode in {"knowledge-generate", "knowledge-rebuild"}
            and args.knowledge != "off",
            "output_model": "image-based" if mode == "knowledge-generate" else "object-level-editable",
            "reason": (
                "reference-like input with requested knowledge enrichment"
                if mode == "knowledge-rebuild"
                else "reference-like input without requested knowledge enrichment"
                if mode == "image-rebuild"
                else "brief, outline, or report input"
            ),
        }
    )
    return 0


def binding_template() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "mode": "knowledge-rebuild",
        "status": "draft",
        "pages": [
            {
                "page_dir": "pages/page_001",
                "speaker_notes": "Explain the page's main claim in the presentation language.",
                "bindings": [
                    {
                        "element_id": "text_001",
                        "replacement_text": "Reviewed replacement text",
                        "claim_type": "fact",
                        "evidence_ids": ["ev_001"],
                        "source_ids": ["file_x"],
                        "fit_policy": "preserve-box",
                    }
                ],
            }
        ],
    }


def command_init(args: argparse.Namespace) -> int:
    project_dir = Path(args.project_dir).expanduser().resolve()
    source = str(Path(args.source).expanduser().resolve()) if args.source else None
    if source and not Path(source).exists():
        raise SystemExit(f"Source does not exist: {source}")
    if args.mode == "auto":
        mode, input_kind = choose_mode(
            source=source,
            input_kind=args.input_kind,
            knowledge=args.knowledge,
            editable=args.editable,
        )
    else:
        mode = args.mode
        input_kind = infer_input_kind(source, args.input_kind)
    if mode in {"image-rebuild", "knowledge-rebuild"} and not source:
        raise SystemExit(f"{mode} requires --source")
    project_dir.mkdir(parents=True, exist_ok=True)
    for child in ("knowledge", "pages", "origin_image", "prompts", "final"):
        (project_dir / child).mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "skill": "ppt-knowledge-studio",
        "mode": mode,
        "input_kind": input_kind,
        "source": source,
        "topic": args.topic or "",
        "audience": args.audience or "",
        "goal": args.goal or "",
        "knowledge_enabled": mode in {"knowledge-generate", "knowledge-rebuild"}
        and args.knowledge != "off",
        "output_model": "image-based" if mode == "knowledge-generate" else "object-level-editable",
        "citation_policy": "speaker_notes",
        "created_at": now_iso(),
        "config_home": str(RUNTIME_HOME),
    }
    write_json(project_dir / "studio_project.json", payload)
    if mode == "knowledge-rebuild":
        write_json(project_dir / "content_binding.template.json", binding_template())
    print_json({"initialized": True, "project": payload, "workflow": project_state(project_dir)})
    return 0


def command_doctor(_: argparse.Namespace) -> int:
    required = [
        SKILL_ROOT / "SKILL.md",
        KNOWLEDGE_DIR / "retrieve_knowledge.py",
        KNOWLEDGE_DIR / "knowledge_runtime.py",
        REBUILD_DIR / "workflow_controller.py",
        REBUILD_DIR / "prepare_page.py",
        SKILL_ROOT / "package.json",
        SKILL_ROOT / "requirements.txt",
    ]
    missing = [str(path) for path in required if not path.is_file()]
    imports = {}
    for name in ("PIL", "filelock"):
        imports[name] = importlib.util.find_spec(name) is not None
    warnings = []
    if not imports["filelock"]:
        warnings.append(
            "filelock is not available in the current Python; run "
            "scripts/knowledge/codex_ppt_runtime.py bootstrap before full-deck slide-state work"
        )
    payload = {
        "skill_root": str(SKILL_ROOT),
        "runtime_home": str(RUNTIME_HOME),
        "knowledge_env": str(RUNTIME_HOME / "knowledge.env"),
        "knowledge_env_exists": (RUNTIME_HOME / "knowledge.env").is_file(),
        "missing_files": missing,
        "python_imports": imports,
        "warnings": warnings,
        "passed": not missing and imports["PIL"],
    }
    print_json(payload)
    return 0 if payload["passed"] else 1


def command_knowledge_doctor(args: argparse.Namespace) -> int:
    command = [sys.executable, str(KNOWLEDGE_DIR / "knowledge_runtime.py"), "doctor"]
    if args.check_api:
        command.extend(["--check-api", "--query", args.query])
    return run(command)


def command_knowledge_config(args: argparse.Namespace) -> int:
    command = [sys.executable, str(KNOWLEDGE_DIR / "knowledge_runtime.py"), "config"]
    if args.api_key:
        command.extend(["--api-key", args.api_key])
    if args.workspace_id:
        command.extend(["--workspace-id", args.workspace_id])
    if args.service_id:
        command.extend(["--service-id", args.service_id])
    if args.base_url:
        command.extend(["--base-url", args.base_url])
    return run(command)


def command_migrate_config(args: argparse.Namespace) -> int:
    source = Path(args.from_path).expanduser().resolve()
    destination = RUNTIME_HOME / "knowledge.env"
    if not source.is_file():
        raise SystemExit(f"Source configuration does not exist: {source}")
    if destination.exists() and not args.force:
        raise SystemExit(f"Destination already exists: {destination}; use --force to replace it")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    try:
        destination.chmod(0o600)
    except OSError:
        pass
    print_json({"migrated": True, "source": str(source), "destination": str(destination)})
    return 0


def command_retrieve(args: argparse.Namespace) -> int:
    project_dir = Path(args.project_dir).expanduser().resolve()
    request = project_dir / "knowledge" / "knowledge_request.json"
    out_dir = project_dir / "knowledge"
    if not request.is_file():
        raise SystemExit(f"Missing request: {request}")
    command = [
        sys.executable,
        str(KNOWLEDGE_DIR / "retrieve_knowledge.py"),
        "--request",
        str(request),
        "--out-dir",
        str(out_dir),
    ]
    if args.force:
        command.append("--force")
    code = run(command)
    if code:
        return code
    code = run(
        [
            sys.executable,
            str(KNOWLEDGE_DIR / "build_evidence_pack.py"),
            "--results",
            str(out_dir / "retrieval_results.jsonl"),
            "--out-dir",
            str(out_dir),
        ]
    )
    if code == 0:
        print_json(project_state(project_dir))
    return code


def command_prepare_page(args: argparse.Namespace) -> int:
    return run(
        [
            sys.executable,
            str(REBUILD_DIR / "prepare_page.py"),
            str(Path(args.source).expanduser().resolve()),
            str(Path(args.page_dir).expanduser().resolve()),
        ]
    )


def command_rebuild(args: argparse.Namespace) -> int:
    if not args.rebuild_args:
        raise SystemExit("rebuild requires an action such as compile, next-job, record, finish, or merge")
    return run(
        [
            sys.executable,
            str(REBUILD_DIR / "workflow_controller.py"),
            *args.rebuild_args,
        ]
    )


def command_binding(args: argparse.Namespace) -> int:
    return run(
        [
            sys.executable,
            str(SKILL_ROOT / "scripts" / "content_binding.py"),
            args.action,
            str(Path(args.project_dir).expanduser().resolve()),
        ]
    )


def secret_findings(project_dir: Path) -> list[str]:
    patterns = [
        re.compile(r"DASHSCOPE_API_KEY\s*=\s*[^<\s][^\s]*", re.I),
        re.compile(r"OPENAI_API_KEY\s*=\s*[^<\s][^\s]*", re.I),
        re.compile(r"Authorization\s*:\s*Bearer\s+\S+", re.I),
    ]
    findings: list[str] = []
    for path in project_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        if path.stat().st_size > 5 * 1024 * 1024:
            continue
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            continue
        if any(pattern.search(text) for pattern in patterns):
            findings.append(str(path))
    return findings


def command_validate(args: argparse.Namespace) -> int:
    project_dir = Path(args.project_dir).expanduser().resolve()
    errors: list[str] = []
    warnings: list[str] = []
    spec_path = project_dir / "studio_project.json"
    if not spec_path.is_file():
        errors.append(f"missing {spec_path}")
        spec = {}
    else:
        spec = read_json(spec_path)
        if spec.get("mode") not in MODES:
            errors.append("studio_project.json has an unsupported mode")
    secrets = secret_findings(project_dir) if project_dir.exists() else []
    if secrets:
        errors.append("possible secret values found in project artifacts")
    state = project_state(project_dir) if spec else {"phase": "uninitialized"}
    if args.require_final and not state.get("final_pptx"):
        errors.append("no final PPTX exists under final/")
    if not args.require_final and state.get("phase") != "delivered":
        warnings.append(f"project is structurally valid but incomplete: {state.get('phase')}")
    payload = {
        "passed": not errors,
        "project_dir": str(project_dir),
        "mode": spec.get("mode"),
        "phase": state.get("phase"),
        "errors": errors,
        "warnings": warnings,
        "secret_findings": secrets,
    }
    write_json(project_dir / "studio-validation.json", payload)
    print_json(payload)
    return 0 if payload["passed"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    route = subparsers.add_parser("route", help="Choose one workflow without writing files")
    route.add_argument("--source")
    route.add_argument(
        "--input-kind",
        choices=("auto", "brief", "outline", "report", "image", "scan", "image-pdf", "image-ppt"),
        default="auto",
    )
    route.add_argument("--knowledge", choices=("auto", "on", "off"), default="auto")
    route.add_argument("--editable", choices=("auto", "on", "off"), default="auto")
    route.set_defaults(func=command_route)

    init = subparsers.add_parser("init", help="Create a routed project contract")
    init.add_argument("project_dir")
    init.add_argument("--mode", choices=("auto", *sorted(MODES)), default="auto")
    init.add_argument("--source")
    init.add_argument(
        "--input-kind",
        choices=("auto", "brief", "outline", "report", "image", "scan", "image-pdf", "image-ppt"),
        default="auto",
    )
    init.add_argument("--knowledge", choices=("auto", "on", "off"), default="auto")
    init.add_argument("--editable", choices=("auto", "on", "off"), default="auto")
    init.add_argument("--topic")
    init.add_argument("--audience")
    init.add_argument("--goal")
    init.set_defaults(func=command_init)

    doctor = subparsers.add_parser("doctor", help="Check the integrated skill runtime")
    doctor.set_defaults(func=command_doctor)

    knowledge_doctor = subparsers.add_parser("knowledge-doctor", help="Check isolated Bailian configuration")
    knowledge_doctor.add_argument("--check-api", action="store_true")
    knowledge_doctor.add_argument("--query", default="测试知识库连接")
    knowledge_doctor.set_defaults(func=command_knowledge_doctor)

    config = subparsers.add_parser("knowledge-config", help="Write isolated Bailian configuration")
    config.add_argument("--api-key")
    config.add_argument("--workspace-id")
    config.add_argument("--service-id")
    config.add_argument("--base-url")
    config.set_defaults(func=command_knowledge_config)

    migrate = subparsers.add_parser("migrate-config", help="Explicitly copy an existing knowledge.env")
    migrate.add_argument("--from-path", default="~/.codex-ppt-skill/knowledge.env")
    migrate.add_argument("--force", action="store_true")
    migrate.set_defaults(func=command_migrate_config)

    retrieve = subparsers.add_parser("retrieve", help="Retrieve and normalize project knowledge")
    retrieve.add_argument("project_dir")
    retrieve.add_argument("--force", action="store_true")
    retrieve.set_defaults(func=command_retrieve)

    prepare = subparsers.add_parser("prepare-page", help="Normalize one raster page")
    prepare.add_argument("source")
    prepare.add_argument("page_dir")
    prepare.set_defaults(func=command_prepare_page)

    rebuild = subparsers.add_parser("rebuild", help="Delegate to the editable rebuild controller")
    rebuild.add_argument("rebuild_args", nargs=argparse.REMAINDER)
    rebuild.set_defaults(func=command_rebuild)

    binding = subparsers.add_parser("binding", help="Validate or apply hybrid content bindings")
    binding.add_argument("action", choices=("validate", "apply"))
    binding.add_argument("project_dir")
    binding.set_defaults(func=command_binding)

    status = subparsers.add_parser("status", help="Inspect routed project state")
    status.add_argument("project_dir")
    status.set_defaults(
        func=lambda args: (print_json(project_state(Path(args.project_dir).expanduser().resolve())) or 0)
    )

    validate = subparsers.add_parser("validate", help="Validate project structure and secret isolation")
    validate.add_argument("project_dir")
    validate.add_argument("--require-final", action="store_true")
    validate.set_defaults(func=command_validate)
    return parser


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
