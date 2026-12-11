"""Ollama local LLM client implementation."""

from __future__ import annotations

from typing import Any, TypeVar

import httpx
from pydantic import BaseModel

from app.llm.base import LLMConfigurationError, LLMGenerationError, generate_validated_json

T = TypeVar("T", bound=BaseModel)


class OllamaLLMClient:
    """LLMClient backed by a local or remote Ollama server."""

    def __init__(self, base_url: str, model: str, timeout: float = 60.0) -> None:
        if not model:
            raise LLMConfigurationError("LLM_MODEL must be set for LLM_PROVIDER=ollama.")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def _chat(self, system: str, user: str, temperature: float, json_mode: bool = False) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "stream": False,
            "options": {"temperature": temperature},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if json_mode:
            payload["format"] = "json"

        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(f"{self.base_url}/api/chat", json=payload)
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            raise LLMGenerationError(f"Ollama request failed: {exc}") from exc

        message = data.get("message", {})
        return str(message.get("content", "")).strip()

    def generate(self, system: str, user: str, temperature: float = 0.2) -> str:
        """Generate a text response using Ollama `/api/chat`."""
        return self._chat(system, user, temperature=temperature, json_mode=False)

    def generate_json(self, system: str, user: str, schema: type[T]) -> T:
        """Generate and validate JSON output against `schema` with retries."""
        return generate_validated_json(
            lambda sys_prompt, usr_prompt, temp: self._chat(
                sys_prompt, usr_prompt, temperature=temp, json_mode=True
            ),
            system,
            user,
            schema,
            max_retries=2,
        )
