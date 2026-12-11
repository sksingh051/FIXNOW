"""Deterministic mock LLM client for offline development and pytest runs."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any, TypeVar

from pydantic import BaseModel

from app.llm.base import generate_validated_json

T = TypeVar("T", bound=BaseModel)


class MockLLMClient:
    """In-memory deterministic LLMClient requiring no API keys."""

    def __init__(
        self,
        queued_responses: Sequence[str] | None = None,
        schema_responder: Callable[[str, str, type[BaseModel]], str] | None = None,
    ) -> None:
        self._queue: list[str] = list(queued_responses or [])
        self._schema_responder = schema_responder
        self.calls: list[dict[str, Any]] = []

    def generate(self, system: str, user: str, temperature: float = 0.2) -> str:
        """Return next queued response or a deterministic fallback text reply."""
        self.calls.append({"system": system, "user": user, "temperature": temperature})
        if self._queue:
            return self._queue.pop(0)
        return "Mock LLM response: follow the retrieved appliance manual instructions carefully."

    def generate_json(self, system: str, user: str, schema: type[T]) -> T:
        """Return validated JSON from queued responses or schema-aware mock synthesis."""
        if self._queue:
            return generate_validated_json(self.generate, system, user, schema, max_retries=2)

        def _respond(sys_prompt: str, usr_prompt: str, temp: float) -> str:
            self.calls.append({"system": sys_prompt, "user": usr_prompt, "temperature": temp})
            if self._schema_responder is not None:
                return self._schema_responder(sys_prompt, usr_prompt, schema)
            return self._default_json_for_schema(usr_prompt, schema)

        return generate_validated_json(_respond, system, user, schema, max_retries=2)

    @staticmethod
    def _default_json_for_schema(user: str, schema: type[BaseModel]) -> str:
        """Build minimal schema-valid JSON payloads for common FixIt schemas."""
        schema_name = schema.__name__.lower()
        lower_user = user.lower()

        if "symptom" in schema_name:
            device_type = (
                "washing_machine" if "wash" in lower_user or "spin" in lower_user else "split_ac"
            )
            payload: dict[str, Any] = {
                "device_type": device_type,
                "symptoms": ["not cooling"] if device_type == "split_ac" else ["not draining"],
                "error_code": None,
                "onset": None,
                "already_tried": [],
                "normalized_query": user.strip()[:200],
                "missing_info": [],
            }
            return json.dumps(payload)

        if "metadata" in schema_name:
            return json.dumps(
                {
                    "brand": "Generic",
                    "model": "DEMO-100",
                    "series": "Series-1",
                    "device_type": "split_ac",
                }
            )

        if "doc2query" in schema_name or "questions" in schema.model_fields:
            return json.dumps(
                {
                    "questions": [
                        "Why is my appliance not working properly?",
                        "What causes this issue?",
                        "How can I fix this safely?",
                    ]
                }
            )

        # Generic fallback: populate required fields by inspecting Pydantic field types
        return json.dumps(_build_minimal_object(schema))


def _build_minimal_object(schema: type[BaseModel]) -> dict[str, Any]:
    """Synthesize minimal valid field values for arbitrary Pydantic models."""
    result: dict[str, Any] = {}
    for name, field_info in schema.model_fields.items():
        if not field_info.is_required():
            continue
        annotation = field_info.annotation
        if annotation is str:
            result[name] = f"mock_{name}"
        elif annotation is int:
            result[name] = 1
        elif annotation is float:
            result[name] = 0.5
        elif annotation is bool:
            result[name] = False
        else:
            result[name] = []
    return result
