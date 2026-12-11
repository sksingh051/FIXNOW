"""LLM client protocol, shared JSON validation/retry logic, and exceptions."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """Base error for LLM client operations."""


class LLMConfigurationError(LLMError):
    """Raised when required provider credentials or model settings are missing."""


class LLMGenerationError(LLMError):
    """Raised when an LLM call fails or returns invalid structured output."""


@runtime_checkable
class LLMClient(Protocol):
    """Provider-agnostic interface for text and structured JSON generation."""

    def generate(self, system: str, user: str, temperature: float = 0.2) -> str:
        """Generate a plain-text completion."""
        ...

    def generate_json(self, system: str, user: str, schema: type[T]) -> T:
        """Generate and validate a response matching the given Pydantic model."""
        ...


def extract_json_payload(raw_text: str) -> str:
    """Extract raw JSON text from an LLM response, stripping markdown fences if present."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    if cleaned.startswith("{") or cleaned.startswith("["):
        return cleaned

    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        return cleaned[first_brace : last_brace + 1]

    first_bracket = cleaned.find("[")
    last_bracket = cleaned.rfind("]")
    if first_bracket != -1 and last_bracket > first_bracket:
        return cleaned[first_bracket : last_bracket + 1]

    return cleaned


def generate_validated_json(
    generate_fn: Callable[[str, str, float], str],
    system: str,
    user: str,
    schema: type[T],
    max_retries: int = 2,
) -> T:
    """Invoke `generate_fn` and validate output against `schema`, retrying on invalid JSON."""
    schema_json = json.dumps(schema.model_json_schema(), indent=2)
    augmented_system = (
        f"{system}\n\n"
        "You MUST respond with valid JSON only (no markdown prose) matching this JSON Schema:\n"
        f"{schema_json}"
    ).strip()

    last_error: Exception | None = None
    prompt_user = user

    for attempt in range(max_retries + 1):
        raw_output = generate_fn(augmented_system, prompt_user, 0.0)
        payload = extract_json_payload(raw_output)
        try:
            return schema.model_validate_json(payload)
        except (ValidationError, ValueError) as exc:
            last_error = exc
            if attempt < max_retries:
                prompt_user = (
                    f"{user}\n\n"
                    f"Your previous response was invalid JSON or failed schema validation:\n{exc}\n"
                    "Return ONLY corrected valid JSON matching the schema."
                )

    raise LLMGenerationError(
        f"Failed to produce valid {schema.__name__} JSON after {max_retries + 1} attempts: "
        f"{last_error}"
    )
