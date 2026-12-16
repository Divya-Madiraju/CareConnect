"""Database backup, restore, and integrity verification utility for CareConnect."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _list_sqlite_tables(db_path: Path) -> list[str]:
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
        ).fetchall()
    return [str(row[0]) for row in rows]


def backup_sqlite_database(source_db: Path, backup_dir: Path) -> dict[str, Any]:
    """Create a consistent SQLite hot backup using sqlite3.Connection.backup and SHA-256 checksum."""
    if not source_db.is_file():
        raise FileNotFoundError(f"Source database not found: {source_db}")
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest_path = backup_dir / f"{source_db.stem}_{stamp}.db"

    with sqlite3.connect(source_db) as src, sqlite3.connect(dest_path) as dst:
        src.backup(dst)

    digest = hashlib.sha256(dest_path.read_bytes()).hexdigest()
    tables = _list_sqlite_tables(dest_path)
    manifest = {
        "backup_file": str(dest_path),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "size_bytes": dest_path.stat().st_size,
        "sha256": digest,
        "table_count": len(tables),
        "tables": tables,
    }
    manifest_path = dest_path.with_suffix(".manifest.json")
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def verify_backup_manifest(manifest_path: Path) -> dict[str, Any]:
    """Non-destructively verify backup file presence, SHA-256 digest, and SQLite table counts."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    backup_file = Path(manifest["backup_file"])
    actual_sha = hashlib.sha256(backup_file.read_bytes()).hexdigest()
    if actual_sha != manifest["sha256"]:
        raise ValueError("Backup integrity check failed: SHA-256 checksum mismatch.")
    tables = _list_sqlite_tables(backup_file)
    expected_count = manifest.get("table_count")
    if expected_count is not None and len(tables) != int(expected_count):
        raise ValueError(f"Backup table count mismatch: expected {expected_count}, found {len(tables)}.")
    return {
        "backup_file": str(backup_file),
        "checksum_verified": True,
        "table_count": len(tables),
    }


def restore_and_verify_sqlite(manifest_path: Path, target_db: Path) -> dict[str, Any]:
    """Verify backup checksum against manifest and restore to target database path."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    verified = verify_backup_manifest(manifest_path)
    backup_file = Path(manifest["backup_file"])

    target_db.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(backup_file, target_db)
    with sqlite3.connect(target_db) as conn:
        integrity = conn.execute("PRAGMA integrity_check;").fetchone()
    restored_tables = _list_sqlite_tables(target_db)
    return {
        "restored_to": str(target_db),
        "checksum_verified": verified["checksum_verified"],
        "sqlite_integrity": integrity[0] if integrity else "unknown",
        "table_count": len(restored_tables),
        "table_count_verified": len(restored_tables) == verified["table_count"],
    }
