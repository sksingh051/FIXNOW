"""OpenAI-compatible LLM client (supports OpenAI, Groq, and Gemini OpenAI-compat)."""

from __future__ import annotations

from typing import Any, TypeVar

from openai import OpenAI
from pydantic import BaseModel

from app.llm.base import LLMConfigurationError, LLMGenerationError, generate_validated_json

T = TypeVar("T", bound=BaseModel)


class OpenAILLMClient:
    """LLMClient backed by the OpenAI Chat Completions API or compatible endpoints."""

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str | None = None,
        provider_label: str = "openai",
    ) -> None:
        if not api_key:
            raise LLMConfigurationError(f"API key is required for LLM_PROVIDER={provider_label}.")
        if not model:
            raise LLMConfigurationError(f"LLM_MODEL must be set for LLM_PROVIDER={provider_label}.")
        self.model = model
        self.provider_label = provider_label
        self._client = OpenAI(api_key=api_key, base_url=base_url or None)

    def _chat_complete(
        self,
        system: str,
        user: str,
        temperature: float,
        json_mode: bool = False,
    ) -> str:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        try:
            response = self._client.chat.completions.create(**kwargs)
        except Exception as exc:
            if json_mode:
                # Some OpenAI-compatible models/endpoints reject response_format; retry plain.
                kwargs.pop("response_format", None)
                try:
                    response = self._client.chat.completions.create(**kwargs)
                except Exception as fallback_exc:
                    raise LLMGenerationError(
                        f"{self.provider_label} request failed: {fallback_exc}"
                    ) from fallback_exc
            else:
                raise LLMGenerationError(f"{self.provider_label} request failed: {exc}") from exc

        content = response.choices[0].message.content if response.choices else ""
        return (content or "").strip()

    def generate(self, system: str, user: str, temperature: float = 0.2) -> str:
        """Generate a text response using OpenAI Chat Completions."""
        return self._chat_complete(system, user, temperature=temperature, json_mode=False)

    def generate_json(self, system: str, user: str, schema: type[T]) -> T:
        """Generate and validate JSON output against `schema` with retries."""
        return generate_validated_json(
            lambda sys_prompt, usr_prompt, temp: self._chat_complete(
                sys_prompt, usr_prompt, temperature=temp, json_mode=True
            ),
            system,
            user,
            schema,
            max_retries=2,
        )
