from __future__ import annotations

import ast
import re
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = REPO_ROOT / "ppt-knowledge-studio"

REQUIRED_FILES = (
    REPO_ROOT / "LICENSE",
    SKILL_ROOT / "SKILL.md",
    SKILL_ROOT / "agents" / "openai.yaml",
    SKILL_ROOT / "scripts" / "workflow_controller.py",
    SKILL_ROOT / "scripts" / "content_binding.py",
    SKILL_ROOT / "package.json",
    SKILL_ROOT / "requirements.txt",
)

FORBIDDEN_DIRECTORIES = {"node_modules", "__pycache__", ".venv", ".pytest_cache"}
FORBIDDEN_NAMES = {".env", "knowledge.env"}
TEXT_SUFFIXES = {
    "",
    ".md",
    ".py",
    ".mjs",
    ".js",
    ".json",
    ".yaml",
    ".yml",
    ".txt",
    ".ps1",
    ".example",
    ".gitignore",
    ".gitattributes",
    ".clawhubignore",
}

SECRET_PATTERNS = {
    "API-key-shaped value": re.compile(r"\bsk-[A-Za-z0-9._-]{20,}\b"),
    "Bearer token": re.compile(r"(?i)authorization\s*:\s*bearer\s+[A-Za-z0-9._-]{16,}"),
}

PERSONAL_PATH_PATTERNS = {
    "Windows user path": re.compile(r"(?i)[A-Z]:\\Users\\[^\\\s]+"),
    "local Codex data path": re.compile(r"(?i)[A-Z]:\\CodexData(?:\\|\b)"),
}


def relative(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def validate_frontmatter(errors: list[str]) -> None:
    path = SKILL_ROOT / "SKILL.md"
    text = path.read_text(encoding="utf-8-sig")
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.DOTALL)
    if not match:
        errors.append("ppt-knowledge-studio/SKILL.md has invalid YAML frontmatter boundaries")
        return

    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        fields[key.strip()] = value.strip().strip('"').strip("'")

    if fields.get("name") != "ppt-knowledge-studio":
        errors.append("SKILL.md frontmatter name must be ppt-knowledge-studio")
    if not fields.get("description"):
        errors.append("SKILL.md frontmatter description is missing")
    extra = sorted(set(fields) - {"name", "description"})
    if extra:
        errors.append(f"SKILL.md frontmatter contains unsupported fields: {', '.join(extra)}")


def iter_text_files() -> list[Path]:
    files: list[Path] = []
    for path in REPO_ROOT.rglob("*"):
        if not path.is_file() or ".git" in path.parts:
            continue
        if path.suffix.lower() in TEXT_SUFFIXES or path.name in TEXT_SUFFIXES:
            files.append(path)
    return files


def main() -> int:
    errors: list[str] = []

    for path in REQUIRED_FILES:
        if not path.is_file():
            errors.append(f"missing required file: {relative(path)}")

    for path in REPO_ROOT.rglob("*"):
        if path.is_dir() and path.name in FORBIDDEN_DIRECTORIES:
            errors.append(f"forbidden directory: {relative(path)}")
        if path.is_file() and path.name in FORBIDDEN_NAMES:
            errors.append(f"forbidden secret file: {relative(path)}")

    if (SKILL_ROOT / "README.md").exists():
        errors.append("README.md belongs at repository root, not inside the Skill directory")

    if (SKILL_ROOT / "LICENSE").exists():
        errors.append("unexpected Skill-level LICENSE; review upstream licensing before publishing")

    license_path = REPO_ROOT / "LICENSE"
    if license_path.is_file():
        license_text = license_path.read_text(encoding="utf-8-sig")
        if "MIT License" not in license_text or "Copyright (c) 2026 daidai1129" not in license_text:
            errors.append("root LICENSE is not the expected MIT license for daidai1129")

    if (SKILL_ROOT / "SKILL.md").is_file():
        validate_frontmatter(errors)

    python_files = list(SKILL_ROOT.rglob("*.py"))
    for path in python_files:
        try:
            ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        except (SyntaxError, UnicodeError) as exc:
            errors.append(f"Python syntax/encoding error in {relative(path)}: {exc}")

    for path in iter_text_files():
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeError as exc:
            errors.append(f"text encoding error in {relative(path)}: {exc}")
            continue

        for label, pattern in SECRET_PATTERNS.items():
            if pattern.search(text):
                errors.append(f"{label} found in {relative(path)}")
        for label, pattern in PERSONAL_PATH_PATTERNS.items():
            if pattern.search(text):
                errors.append(f"{label} found in {relative(path)}")

    if errors:
        print("Repository validation: FAIL")
        for error in errors:
            print(f"- {error}")
        return 1

    print("Repository validation: PASS")
    print(f"Python syntax: PASS ({len(python_files)} files)")
    print("Secrets and personal paths: PASS")
    print("Forbidden generated files: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
