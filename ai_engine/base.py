"""Shared governance cards and explainability contracts for CareConnect AI/ML models."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class ModelGovernanceCard:
    model_id: str
    model_version: str
    intended_purpose: str
    input_features: list[str]
    output_definition: str
    training_data_provenance: str
    validation_methodology: str
    evaluation_metrics: dict[str, float]
    known_limitations: str
    bias_evaluation: str
    human_oversight_requirements: str
    advisory_only: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_governance_card(card: ModelGovernanceCard | dict[str, Any]) -> list[str]:
    """Verify a model governance card satisfies CareConnect AI advisory-only safety contracts."""
    data = card.to_dict() if isinstance(card, ModelGovernanceCard) else card
    violations: list[str] = []
    if data.get("advisory_only") is not True:
        violations.append("advisory_only must be True for all clinical/operational models.")
    if not str(data.get("human_oversight_requirements") or "").strip():
        violations.append("human_oversight_requirements must be non-empty.")
    if not str(data.get("known_limitations") or "").strip():
        violations.append("known_limitations must be documented.")
    if not data.get("evaluation_metrics"):
        violations.append("evaluation_metrics must contain at least one metric.")
    return violations
