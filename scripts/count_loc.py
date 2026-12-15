"""Verified first-party source Lines of Code (LOC) counter for CareConnect.

Counts non-empty, non-comment-only lines across first-party source files while
strictly excluding dependencies, virtual environments, build artifacts, minified
assets, and generated datasets. Reports production, test, and documentation
counts separately.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "dist",
    "build",
    ".vite",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "htmlcov",
    "coverage",
    "playwright-report",
    "test-results",
    "local_storage",
    "uploads",
    "datasets",
}

LANGUAGE_EXTENSIONS = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript (TSX)",
    ".js": "JavaScript",
    ".jsx": "JavaScript (JSX)",
    ".css": "CSS",
    ".html": "HTML",
    ".sql": "SQL",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".sh": "Shell",
    ".ps1": "PowerShell",
    ".md": "Markdown",
    ".json": "JSON",
}

EXCLUDED_FILE_SUFFIXES = (".min.js", ".min.css", ".lock", "-lock.json")
EXCLUDED_FILENAMES = {"package-lock.json", "pnpm-lock.yaml", "yarn.lock"}


@dataclass
class CategoryStats:
    files: int = 0
    total_lines: int = 0
    code_lines: int = 0
    comment_lines: int = 0
    blank_lines: int = 0


def classify_bucket(rel_path: Path) -> str:
    parts = rel_path.parts
    if not parts:
        return "other"
    if "tests" in parts or rel_path.name.startswith("test_") or rel_path.name.endswith((".test.ts", ".test.tsx", ".spec.ts")):
        return "tests"
    if parts[0] == "documentation" or rel_path.suffix == ".md":
        return "documentation"
    if parts[0] == "frontend":
        return "frontend"
    if parts[0] == "ai_engine":
        return "ai_ml"
    if parts[0] in {"backend", "modules", "database"}:
        return "backend"
    if parts[0] in {"scripts", "docker", "deployment", "monitoring", ".github"}:
        return "devops_tooling"
    return "root_config"


def count_file_lines(path: Path, language: str) -> tuple[int, int, int, int]:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return (0, 0, 0, 0)

    lines = text.splitlines()
    total = len(lines)
    blank = 0
    comments = 0
    code = 0
    in_block_comment = False

    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            blank += 1
            continue

        if language == "Python":
            if stripped.startswith("#"):
                comments += 1
            else:
                code += 1
        elif language in {"TypeScript", "TypeScript (TSX)", "JavaScript", "JavaScript (JSX)", "CSS"}:
            if in_block_comment:
                comments += 1
                if "*/" in stripped:
                    in_block_comment = False
            elif stripped.startswith("/*"):
                comments += 1
                if "*/" not in stripped:
                    in_block_comment = True
            elif stripped.startswith("//"):
                comments += 1
            else:
                code += 1
        elif language == "SQL":
            if stripped.startswith("--"):
                comments += 1
            else:
                code += 1
        elif language in {"YAML", "Shell", "PowerShell"}:
            if stripped.startswith("#"):
                comments += 1
            else:
                code += 1
        else:
            code += 1

    return (total, code, comments, blank)


def scan_repository(root: Path) -> dict:
    by_language: dict[str, CategoryStats] = defaultdict(CategoryStats)
    by_bucket: dict[str, CategoryStats] = defaultdict(CategoryStats)
    total_stats = CategoryStats()

    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if any(part in EXCLUDED_DIRS for part in rel.parts):
            continue
        if path.name in EXCLUDED_FILENAMES or path.name.endswith(EXCLUDED_FILE_SUFFIXES):
            continue
        language = LANGUAGE_EXTENSIONS.get(path.suffix.lower())
        if not language:
            continue

        total, code, comments, blank = count_file_lines(path, language)
        bucket = classify_bucket(rel)

        for target in (by_language[language], by_bucket[bucket], total_stats):
            target.files += 1
            target.total_lines += total
            target.code_lines += code
            target.comment_lines += comments
            target.blank_lines += blank

    source_only_code = sum(
        stats.code_lines
        for lang, stats in by_language.items()
        if lang not in {"Markdown", "JSON"}
    )

    return {
        "root": str(root),
        "excluded_dirs": sorted(EXCLUDED_DIRS),
        "summary": {
            "files": total_stats.files,
            "total_lines": total_stats.total_lines,
            "code_lines_including_docs_json": total_stats.code_lines,
            "meaningful_source_code_lines": source_only_code,
            "comment_lines": total_stats.comment_lines,
            "blank_lines": total_stats.blank_lines,
        },
        "by_bucket": {k: vars(v) for k, v in sorted(by_bucket.items())},
        "by_language": {k: vars(v) for k, v in sorted(by_language.items())},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Count CareConnect first-party LOC.")
    parser.add_argument("--root", default=".", help="Repository root path")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    args = parser.parse_args()

    report = scan_repository(Path(args.root).resolve())
    if args.json:
        print(json.dumps(report, indent=2))
        return

    s = report["summary"]
    print("CareConnect Verified LOC Report")
    print("=" * 60)
    print(f"Files scanned                   : {s['files']}")
    print(f"Meaningful source LOC (no MD/JSON): {s['meaningful_source_code_lines']}")
    print(f"Code lines (incl. MD/JSON)      : {s['code_lines_including_docs_json']}")
    print(f"Comment lines                   : {s['comment_lines']}")
    print(f"Blank lines                     : {s['blank_lines']}")
    print("\nBy Bucket (code lines):")
    for bucket, stats in report["by_bucket"].items():
        print(f"  {bucket:<18} files={stats['files']:<5} code={stats['code_lines']:<8}")
    print("\nBy Language (code lines):")
    for lang, stats in report["by_language"].items():
        print(f"  {lang:<20} files={stats['files']:<5} code={stats['code_lines']:<8}")


if __name__ == "__main__":
    main()
