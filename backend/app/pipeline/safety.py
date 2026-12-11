"""Deterministic safety classification and post-processing rules."""

from __future__ import annotations

import re

from app.schemas.common import ConfidenceLevel, SafetyLevel
from app.schemas.pipeline import DiagnosisAnswer, LLMDiagnosisPayload, RepairStep

STANDARD_DISCLAIMER = (
    "Safety notice: Always switch off and unplug the appliance before inspecting accessible "
    "parts. Never attempt refrigerant, high-voltage, PCB, or sealed-component repairs yourself."
)

WARRANTY_WARNING = (
    "This device is under warranty. Contact authorized service instead of opening it; "
    "DIY may void warranty."
)

TECHNICIAN_KEYWORDS: tuple[str, ...] = (
    "refrigerant",
    "gas refill",
    "gas leak",
    "freon",
    "r32",
    "r410a",
    "r22",
    "compressor",
    "capacitor",
    "mains wiring",
    "live wire",
    "high voltage",
    "pcb",
    "printed circuit",
    "circuit board",
    "control board",
    "inverter board",
    "opening the outdoor unit",
    "open the outdoor unit",
    "outdoor unit cover",
    "sealed unit",
    "drum bearing",
    "bearing replacement",
    "brazing",
    "burn smell",
    "electrical shock",
)

CAREFUL_KEYWORDS: tuple[str, ...] = (
    "unplug",
    "disconnect power",
    "power off",
    "circuit breaker",
    "drain hose",
    "drain pump",
    "clean the filter",
    "air filter",
    "coil",
    "sharp",
    "hot water",
    "reset",
    "fuse",
    "ladder",
    "drain plug",
    "emergency release",
)


def classify_safety_level(text: str) -> SafetyLevel:
    """Assign a deterministic safety tier (`safe`, `careful`, or `technician`) from text."""
    lower = text.lower()
    for keyword in TECHNICIAN_KEYWORDS:
        if re.search(rf"\b{re.escape(keyword)}\b", lower):
            return SafetyLevel.TECHNICIAN

    for keyword in CAREFUL_KEYWORDS:
        if re.search(rf"\b{re.escape(keyword)}\b", lower):
            return SafetyLevel.CAREFUL

    return SafetyLevel.SAFE


def _higher_safety(a: SafetyLevel, b: SafetyLevel) -> SafetyLevel:
    order = {SafetyLevel.SAFE: 0, SafetyLevel.CAREFUL: 1, SafetyLevel.TECHNICIAN: 2}
    return a if order[a] >= order[b] else b


def apply_safety_postprocessing(
    raw_answer: LLMDiagnosisPayload,
    confidence_level: ConfidenceLevel,
    is_under_warranty: bool,
) -> DiagnosisAnswer:
    """Deterministically enforce blocklist, fallback-confidence, warranty, and disclaimer rules."""
    processed_steps: list[RepairStep] = []
    needs_technician = raw_answer.needs_technician
    has_non_safe_step = False

    for step in raw_answer.steps:
        rule_safety = classify_safety_level(step.text)
        effective_safety = _higher_safety(step.safety, rule_safety)

        if effective_safety != SafetyLevel.SAFE:
            has_non_safe_step = True

        if confidence_level in (ConfidenceLevel.SIMILAR, ConfidenceLevel.GENERIC):
            if effective_safety != SafetyLevel.SAFE:
                needs_technician = True
                processed_steps.append(
                    RepairStep(
                        text=(
                            "Call an authorized technician for this step (exact model manual "
                            "not available for higher-risk checks)."
                        ),
                        safety=SafetyLevel.TECHNICIAN,
                    )
                )
                continue

        if effective_safety == SafetyLevel.TECHNICIAN:
            needs_technician = True

        processed_steps.append(RepairStep(text=step.text, safety=effective_safety))

    warranty_msg = WARRANTY_WARNING if (is_under_warranty and has_non_safe_step) else None

    return DiagnosisAnswer(
        likely_causes=raw_answer.likely_causes,
        steps=processed_steps,
        summary=raw_answer.summary,
        needs_technician=needs_technician,
        citations=raw_answer.citations,
        warranty_warning=warranty_msg,
        disclaimer=STANDARD_DISCLAIMER,
    )
