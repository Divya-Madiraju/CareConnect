"""Extractive clinical report summarization, patient feedback sentiment, administrative chatbot, and coding support."""

from __future__ import annotations

import re
from typing import Any

from ai_engine.base import ModelGovernanceCard

URGENT_SYMPTOM_KEYWORDS = {
    "chest pain",
    "difficulty breathing",
    "shortness of breath",
    "unconscious",
    "seizure",
    "stroke",
    "severe bleeding",
    "suicide",
    "heart attack",
}

ICD10_REFERENCE_CATALOG = [
    ("I10", "Essential (primary) hypertension", {"hypertension", "high blood pressure", "bp"}),
    ("E11.9", "Type 2 diabetes mellitus without complications", {"diabetes", "hyperglycemia", "hba1c", "t2dm"}),
    ("J20.9", "Acute bronchitis, unspecified", {"bronchitis", "acute cough", "wheezing"}),
    ("J06.9", "Acute upper respiratory infection, unspecified", {"uri", "sore throat", "rhinitis", "cold"}),
    ("R50.9", "Fever, unspecified", {"fever", "pyrexia", "febrile"}),
    ("R10.9", "Unspecified abdominal pain", {"abdominal pain", "stomach pain", "epigastric"}),
]


class ClinicalIntelligenceHelpers:
    """Deterministic, transparent NLP & decision-support utilities requiring no paid LLM keys."""

    summarizer_card = ModelGovernanceCard(
        model_id="extractive-summarizer-v1",
        model_version="1.0.0",
        intended_purpose="Assisted extractive summarization of clinical/lab text while preserving source records.",
        input_features=["raw_clinical_text"],
        output_definition="Key extracted sentences strictly drawn from input text.",
        training_data_provenance="Rule-based extractive sentence scorer (zero generative hallucination).",
        validation_methodology="Strict substring preservation verification.",
        evaluation_metrics={"extractive_faithfulness": 1.0},
        known_limitations="Extractive only; clinicians must verify original source documentation.",
        bias_evaluation="Deterministic lexical scoring.",
        human_oversight_requirements="Summary is labeled AI-generated and never replaces the signed medical record.",
    )

    @staticmethod
    def summarize_text(raw_text: str, *, max_sentences: int = 3) -> dict[str, Any]:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", raw_text.strip()) if s.strip()]
        priority_terms = ("abnormal", "critical", "diagnosis", "plan", "follow-up", "medication", "vital", "bp", "spo2")

        def score(sentence: str) -> tuple[int, int]:
            low = sentence.lower()
            hits = sum(1 for t in priority_terms if t in low)
            return (hits, len(sentence))

        ranked = sorted(sentences, key=score, reverse=True)[:max_sentences]
        # Preserve original chronological order
        ordered = [s for s in sentences if s in ranked]
        return {
            "is_ai_generated": True,
            "label": "AI-GENERATED EXTRACTIVE SUMMARY (ORIGINAL RECORD PRESERVED)",
            "summary_sentences": ordered,
            "summary_text": " ".join(ordered),
            "requires_clinician_review": True,
        }

    @staticmethod
    def analyze_feedback(text: str) -> dict[str, Any]:
        low = text.lower()
        positive_words = {"helpful", "clean", "quick", "kind", "caring", "professional", "smooth", "good", "great"}
        negative_words = {"wait", "delay", "rude", "slow", "billing", "error", "dirty", "confused", "long", "bad"}

        pos = sum(1 for w in positive_words if w in low)
        neg = sum(1 for w in negative_words if w in low)
        sentiment = "positive" if pos > neg else ("negative" if neg > pos else "neutral")

        categories = []
        if any(k in low for k in ("wait", "delay", "queue", "long")):
            categories.append("wait_time")
        if any(k in low for k in ("bill", "invoice", "charge", "insurance")):
            categories.append("billing")
        if any(k in low for k in ("doctor", "nurse", "staff", "caring", "rude")):
            categories.append("staff_interaction")
        if not categories:
            categories.append("general_experience")

        return {
            "is_ai_generated": True,
            "sentiment": sentiment,
            "positive_hits": pos,
            "negative_hits": neg,
            "categories": categories,
            "disclaimer": "Operational service feedback only; does not infer patient medical condition.",
        }

    @staticmethod
    def chatbot_reply(message: str) -> dict[str, Any]:
        low = message.lower()
        for kw in URGENT_SYMPTOM_KEYWORDS:
            if kw in low:
                return {
                    "is_ai_generated": True,
                    "escalation_required": True,
                    "intent": "emergency_escalation",
                    "reply": (
                        "URGENT NOTICE: If you or someone nearby is experiencing chest pain, difficulty breathing, "
                        "loss of consciousness, severe bleeding, or stroke symptoms, please seek immediate emergency "
                        "care or call local emergency services right away. This assistant cannot provide medical diagnosis or emergency triage."
                    ),
                }

        if any(k in low for k in ("diagnos", "prescrib", "what medicine", "dose")):
            return {
                "is_ai_generated": True,
                "escalation_required": False,
                "intent": "clinical_boundary_refusal",
                "reply": "I can help with hospital navigation, appointments, visiting hours, and billing FAQs, but I cannot diagnose conditions or prescribe medications. Please consult a qualified clinician.",
            }

        if "visiting" in low or "hours" in low:
            reply = "General inpatient visiting hours are 10:00 AM - 12:00 PM and 4:00 PM - 7:00 PM daily. ICU visits follow unit nurse approval."
            intent = "visiting_hours"
        elif "appointment" in low or "reschedul" in low:
            reply = "You can book, confirm, or reschedule appointments in the Patient Portal under Appointments using your registered patient profile."
            intent = "appointment_guidance"
        elif "bill" in low or "invoice" in low or "insurance" in low:
            reply = "Invoices, payment receipts, and insurance claim statuses are available under Billing & Claims. Contact the billing desk for itemized adjustments."
            intent = "billing_faq"
        else:
            reply = "Welcome to CareConnect Administrative Assistant. Ask about visiting hours, appointment booking/rescheduling, departments, or billing FAQs."
            intent = "general_navigation"

        return {
            "is_ai_generated": True,
            "escalation_required": False,
            "intent": intent,
            "reply": reply,
        }

    @staticmethod
    def suggest_icd10_codes(clinical_text: str) -> dict[str, Any]:
        low = clinical_text.lower()
        suggestions = []
        for code, desc, keywords in ICD10_REFERENCE_CATALOG:
            matched = sorted(k for k in keywords if k in low)
            if matched:
                suggestions.append({
                    "icd10_code": code,
                    "description": desc,
                    "matched_terms": matched,
                    "requires_human_review": True,
                })
        return {
            "is_ai_generated": True,
            "finalized": False,
            "suggestions": suggestions,
            "disclaimer": "Candidate coding suggestions only; requires authorized coder/clinician review before finalization.",
        }

    @staticmethod
    def screen_red_flags(symptom_text: str) -> dict[str, Any]:
        """Screen intake text for emergency red-flag symptoms; strictly advisory, never replaces clinician triage."""
        low = symptom_text.lower()
        matched = sorted(kw for kw in URGENT_SYMPTOM_KEYWORDS if kw in low)
        return {
            "is_ai_generated": True,
            "advisory_only": True,
            "red_flags_detected": len(matched) > 0,
            "matched_keywords": matched,
            "recommended_action": "immediate_clinician_triage" if matched else "standard_intake_review",
            "requires_human_triage": True,
            "disclaimer": "Advisory intake keyword screen only; qualified clinician triage is mandatory.",
        }
