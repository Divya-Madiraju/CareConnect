"""Unit tests for the CareConnect first-party LOC counter."""

from pathlib import Path

from scripts.count_loc import classify_bucket, count_file_lines, scan_repository


def test_count_file_lines_excludes_comments_and_blanks(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text(
        "# Header comment\n\n"
        "def add(a: int, b: int) -> int:\n"
        "    # inline comment\n"
        "    return a + b\n",
        encoding="utf-8",
    )
    total, code, comments, blank = count_file_lines(sample, "Python")
    assert total == 5
    assert code == 2
    assert comments == 2
    assert blank == 1


def test_scan_repository_excludes_node_modules_and_venv(tmp_path: Path) -> None:
    (tmp_path / "backend" / "app").mkdir(parents=True)
    (tmp_path / "backend" / "app" / "main.py").write_text("x = 1\ny = 2\n", encoding="utf-8")

    (tmp_path / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "node_modules" / "pkg" / "index.js").write_text("const a = 1;\n", encoding="utf-8")

    (tmp_path / ".venv" / "lib").mkdir(parents=True)
    (tmp_path / ".venv" / "lib" / "dep.py").write_text("z = 3\n", encoding="utf-8")

    report = scan_repository(tmp_path)
    assert report["summary"]["files"] == 1
    assert report["summary"]["meaningful_source_code_lines"] == 2
    assert report["by_bucket"]["backend"]["code_lines"] == 2


def test_classify_bucket_separates_tests_and_domains() -> None:
    assert classify_bucket(Path("tests/unit/test_auth.py")) == "tests"
    assert classify_bucket(Path("frontend/src/App.tsx")) == "frontend"
    assert classify_bucket(Path("ai_engine/appointment_prediction/model.py")) == "ai_ml"
    assert classify_bucket(Path("backend/app/main.py")) == "backend"
    assert classify_bucket(Path("documentation/ARCHITECTURE.md")) == "documentation"
