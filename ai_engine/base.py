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
