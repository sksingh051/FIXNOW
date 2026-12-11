"""Symptom extraction stage running BEFORE retrieval."""

from __future__ import annotations

import re

from app.llm.base import LLMClient, LLMGenerationError
from app.llm.prompts import SYMPTOM_EXTRACTION_SYSTEM
from app.schemas.pipeline import SymptomExtraction

ERROR_CODE_PATTERN = re.compile(
    r"\b(?:CH\d{2}|[EFPHU]\d{1,2}|[0-9][EF]|UE|OE|DE|LE|PE|FE|CE|IE|SE|TE|AE|HE|SUD|dE)\b"
)

KNOWN_SYMPTOM_PHRASES: dict[str, tuple[str, ...]] = {
    "not cooling": ("not cooling", "warm air", "no cool", "blowing hot"),
    "water leaking": ("leak", "leaking", "dripping", "water on floor"),
    "bad smell": ("smell", "odor", "odour", "musty", "burning"),
    "noisy": ("noise", "noisy", "rattling", "grinding", "banging", "vibrating", "shaking"),
    "ice on coil": ("ice", "frost", "frozen", "icing"),
    "not turning on": ("won't turn on", "not turning on", "no power", "dead", "won't start"),
    "not draining": ("not draining", "won't drain", "water stays", "standing water"),
    "not spinning": ("not spinning", "won't spin", "wet clothes", "soaking wet"),
    "door won't open": ("door won't open", "door stuck", "door locked"),
    "not filling": ("not filling", "no water entering", "won't fill"),
    "remote issue": ("remote", "not responding"),
}


def extract_error_code(text: str) -> str | None:
    """Extract an appliance error code verbatim if present in user text."""
    match = ERROR_CODE_PATTERN.search(text)
    if match:
        return match.group(0)
    code_hint = re.search(
        r"(?:error(?:\s+code)?|fault\s+code)\s*[:#-]?\s*([A-Za-z0-9-]{2,8})",
        text,
        re.IGNORECASE,
    )
    if code_hint:
        candidate = code_hint.group(1).strip("-")
        if any(ch.isdigit() for ch in candidate):
            return candidate
    return None


def _heuristic_symptoms(text: str) -> list[str]:
    lower = text.lower()
    found = [
        label
        for label, phrases in KNOWN_SYMPTOM_PHRASES.items()
        if any(phrase in lower for phrase in phrases)
    ]
    return found


def extract_symptoms(
    user_text: str,
    device_type: str,
    llm_client: LLMClient,
    clarification_rounds: int = 0,
    max_clarification_rounds: int = 2,
) -> SymptomExtraction:
    """Extract structured symptoms and optional clarifying question before retrieval."""
    preserved_code = extract_error_code(user_text)
    prompt_user = (
        f"Appliance type: {device_type}\n"
        f"Clarification rounds already asked: {clarification_rounds} (max {max_clarification_rounds})\n"
        f"User description:\n{user_text}"
    )

    try:
        extracted = llm_client.generate_json(
            system=SYMPTOM_EXTRACTION_SYSTEM,
            user=prompt_user,
            schema=SymptomExtraction,
        )
    except LLMGenerationError:
        extracted = SymptomExtraction(
            device_type=device_type,
            symptoms=_heuristic_symptoms(user_text),
            error_code=preserved_code,
            normalized_query=user_text.strip(),
        )

    # Always preserve device_type and exact user-typed error code
    extracted.device_type = device_type
    if preserved_code and extracted.error_code != preserved_code:
        extracted.error_code = preserved_code

    if not extracted.symptoms:
        extracted.symptoms = _heuristic_symptoms(user_text)

    if not extracted.normalized_query:
        extracted.normalized_query = user_text.strip()

    # Detect vague input if no concrete symptoms and no error code
    words = user_text.strip().split()
    is_vague = (
        not extracted.symptoms
        and not extracted.error_code
        and (len(words) < 5 or bool(extracted.missing_info))
    )

    if clarification_rounds >= max_clarification_rounds:
        extracted.missing_info = []
        extracted.clarifying_question = None
    elif is_vague:
        if not extracted.clarifying_question:
            if device_type == "split_ac":
                extracted.clarifying_question = (
                    "Could you share what exact symptom you notice (e.g., warm air, water leak, "
                    "unusual noise) and whether any error code appears on the display?"
                )
            else:
                extracted.clarifying_question = (
                    "Could you share what stage fails (filling, washing, draining, spinning, or "
                    "door unlock) and whether any error code is shown?"
                )
    else:
        extracted.missing_info = []
        extracted.clarifying_question = None

    return extracted


def build_retrieval_queries(
    extraction: SymptomExtraction,
    raw_user_text: str = "",
) -> tuple[str, str]:
    """Return (bm25_query, dense_query) from extracted symptoms."""
    bm25_parts: list[str] = []
    if extraction.error_code:
        bm25_parts.append(extraction.error_code)
    bm25_parts.extend(extraction.symptoms)
    if "error code" in raw_user_text.lower():
        bm25_parts.append("error code")
    if not bm25_parts:
        bm25_parts.append(extraction.normalized_query)

    bm25_query = " ".join(part for part in bm25_parts if part).strip()
    if raw_user_text.strip() and raw_user_text.strip().lower() not in extraction.normalized_query.lower():
        dense_query = f"{extraction.normalized_query}. {raw_user_text.strip()}".strip()
    else:
        dense_query = extraction.normalized_query or bm25_query
    return bm25_query, dense_query
