"""Anthropic Claude LLM client implementation."""

from __future__ import annotations

from typing import TypeVar

from anthropic import Anthropic
from pydantic import BaseModel

from app.llm.base import LLMConfigurationError, LLMGenerationError, generate_validated_json

T = TypeVar("T", bound=BaseModel)


class AnthropicLLMClient:
    """LLMClient backed by Anthropic Messages API."""

    def __init__(self, api_key: str, model: str, max_tokens: int = 2048) -> None:
        if not api_key:
            raise LLMConfigurationError("ANTHROPIC_API_KEY is required for LLM_PROVIDER=anthropic.")
        if not model:
            raise LLMConfigurationError("LLM_MODEL must be set for LLM_PROVIDER=anthropic.")
        self.model = model
        self.max_tokens = max_tokens
        self._client = Anthropic(api_key=api_key)

    def generate(self, system: str, user: str, temperature: float = 0.2) -> str:
        """Generate a text response using Anthropic Messages API."""
        try:
            response = self._client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                temperature=temperature,
                system=system,
                messages=[{"role": "user", "content": user}],
            )
        except Exception as exc:
            raise LLMGenerationError(f"Anthropic request failed: {exc}") from exc

        text_parts = [block.text for block in response.content if getattr(block, "text", None)]
        return "\n".join(text_parts).strip()

    def generate_json(self, system: str, user: str, schema: type[T]) -> T:
        """Generate and validate JSON output against `schema` with retries."""
        return generate_validated_json(self.generate, system, user, schema, max_retries=2)
