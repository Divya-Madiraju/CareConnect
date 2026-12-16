"""OpenAPI specification exporter and repository hygiene check utility."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.app.core.config import Settings
from backend.app.main import create_app

REQUIRED_REPO_PATHS = (
    ".github/workflows/ci.yml",
    "backend/app/main.py",
    "database/migrations/env.py",
    "documentation/ARCHITECTURE.md",
    "documentation/SECURITY_AND_COMPLIANCE.md",
    "frontend/package.json",
)


def build_openapi_spec(settings: Settings | None = None) -> dict[str, Any]:
    """Build the CareConnect OpenAPI 3.x specification without booting a live HTTP server."""
    cfg = settings or Settings(
        app_env="test",
        test_database_url="sqlite:///:memory:",
        redis_url="",
    )
    app = create_app(cfg)
    return app.openapi()


def export_openapi_json(output_path: Path, *, settings: Settings | None = None) -> dict[str, Any]:
    """Write formatted OpenAPI specification JSON to output_path and return contract summary."""
    spec = build_openapi_spec(settings=settings)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(spec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {
        "output_file": str(output_path),
        "title": spec.get("info", {}).get("title"),
        "version": spec.get("info", {}).get("version"),
        "path_count": len(spec.get("paths", {})),
        "schema_count": len(spec.get("components", {}).get("schemas", {})),
    }


def check_repository_hygiene(repo_root: Path) -> dict[str, Any]:
    """Verify required platform entrypoints exist and no stray SQLite files sit at repo root."""
    missing = [rel for rel in REQUIRED_REPO_PATHS if not (repo_root / rel).exists()]
    stray_dbs = sorted(p.name for p in repo_root.glob("*.db") if p.is_file())
    return {
        "repo_root": str(repo_root),
        "missing_paths": missing,
        "stray_root_dbs": stray_dbs,
        "passed": len(missing) == 0 and len(stray_dbs) == 0,
    }


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    hygiene = check_repository_hygiene(root)
    print(f"Hygiene: {hygiene}")
