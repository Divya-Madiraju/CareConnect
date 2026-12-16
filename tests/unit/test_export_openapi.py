"""Unit tests for OpenAPI specification export and repository hygiene checks."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.export_openapi import check_repository_hygiene, export_openapi_json


def test_export_openapi_json_and_hygiene_checks(tmp_path: Path) -> None:
    out_file = tmp_path / "artifacts" / "openapi.json"
    summary = export_openapi_json(out_file)
    assert out_file.is_file()
    assert summary["path_count"] >= 120
    assert summary["schema_count"] >= 50

    loaded = json.loads(out_file.read_text(encoding="utf-8"))
    assert "/api/v1/health/telemetry" in loaded["paths"]
    assert "/api/v1/organizations/audit-events/summary" in loaded["paths"]

    repo_root = Path(__file__).resolve().parents[2]
    hygiene = check_repository_hygiene(repo_root)
    assert hygiene["missing_paths"] == []

    # Simulate stray DB artifact in an isolated temp workspace
    (tmp_path / "stray_ci_test.db").write_text("temp", encoding="utf-8")
    temp_hygiene = check_repository_hygiene(tmp_path)
    assert temp_hygiene["passed"] is False
    assert "stray_ci_test.db" in temp_hygiene["stray_root_dbs"]
    assert len(temp_hygiene["missing_paths"]) > 0
