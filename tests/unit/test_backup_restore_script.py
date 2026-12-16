"""Unit tests for SQLite backup manifest, table count verification, and restore checks."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from scripts.backup_restore_verify import (
    backup_sqlite_database,
    restore_and_verify_sqlite,
    verify_backup_manifest,
)


def test_backup_records_and_verifies_table_counts_and_tampering(tmp_path: Path) -> None:
    source_db = tmp_path / "care_source.db"
    with sqlite3.connect(source_db) as conn:
        conn.execute("CREATE TABLE organizations (id TEXT PRIMARY KEY, name TEXT NOT NULL);")
        conn.execute("CREATE TABLE patients (id TEXT PRIMARY KEY, mrn TEXT NOT NULL);")
        conn.execute("INSERT INTO organizations VALUES ('o1', 'CareConnect');")

    backup_dir = tmp_path / "backups"
    manifest = backup_sqlite_database(source_db, backup_dir)
    assert manifest["table_count"] == 2
    assert manifest["tables"] == ["organizations", "patients"]

    manifest_path = Path(manifest["backup_file"]).with_suffix(".manifest.json")
    verified = verify_backup_manifest(manifest_path)
    assert verified["checksum_verified"] is True
    assert verified["table_count"] == 2

    restored = restore_and_verify_sqlite(manifest_path, tmp_path / "restored" / "care.db")
    assert restored["sqlite_integrity"] == "ok"
    assert restored["table_count"] == 2
    assert restored["table_count_verified"] is True

    # Tampered manifest table count raises ValueError
    tampered = json.loads(manifest_path.read_text(encoding="utf-8"))
    tampered["table_count"] = 99
    manifest_path.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(ValueError, match="table count mismatch"):
        verify_backup_manifest(manifest_path)
