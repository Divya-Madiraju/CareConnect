"""Verify required CareConnect architecture, security, AI governance, and deployment documentation files."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_required_documentation_files_exist_and_non_empty() -> None:
    required = [
        "README.md",
        "documentation/DEVELOPMENT_ROADMAP.md",
        "documentation/ARCHITECTURE.md",
        "documentation/SECURITY_AND_COMPLIANCE.md",
        "documentation/AI_SAFETY_GOVERNANCE.md",
        "documentation/DEPLOYMENT_AND_TESTING.md",
        "documentation/PHASE13_LIMS_EXPANSION.md",
        "documentation/PHASE13_RIS_EXPANSION.md",
        "documentation/PHASE13_CLINICAL_SAFETY_AND_ACUTE_CARE.md",
        "documentation/PHASE14_INTEROPERABILITY_AND_SPECIALTY.md",
        "documentation/PHASE15_AI_AND_INTELLIGENCE.md",
        "documentation/RELEASE_MILESTONE_100.md",
    ]
    for rel in required:
        p = ROOT / rel
        assert p.is_file(), f"Missing doc: {rel}"
        assert len(p.read_text(encoding="utf-8").strip()) > 100
