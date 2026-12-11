"""Factory for creating the configured LLMClient instance."""

from __future__ import annotations

from app.config import Settings, get_settings
from app.llm.anthropic_client import AnthropicLLMClient
from app.llm.base import LLMClient, LLMConfigurationError
from app.llm.mock_client import MockLLMClient
from app.llm.ollama_client import OllamaLLMClient
from app.llm.openai_client import OpenAILLMClient

GROQ_OPENAI_BASE_URL = "https://api.groq.com/openai/v1"
GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


def create_llm_client(settings: Settings | None = None) -> LLMClient:
    """Instantiate the configured LLMClient based on `LLM_PROVIDER`."""
    cfg = settings or get_settings()
    provider = cfg.llm_provider.lower()

    if provider == "mock":
        return MockLLMClient()

    if provider == "anthropic":
        return AnthropicLLMClient(api_key=cfg.anthropic_api_key, model=cfg.llm_model)

    if provider == "openai":
        return OpenAILLMClient(
            api_key=cfg.openai_api_key,
            model=cfg.llm_model,
            base_url=cfg.openai_base_url or None,
            provider_label="openai",
        )

    if provider == "groq":
        return OpenAILLMClient(
            api_key=cfg.groq_api_key or cfg.openai_api_key,
            model=cfg.llm_model,
            base_url=cfg.openai_base_url or GROQ_OPENAI_BASE_URL,
            provider_label="groq",
        )

    if provider == "gemini":
        return OpenAILLMClient(
            api_key=cfg.gemini_api_key or cfg.openai_api_key,
            model=cfg.llm_model,
            base_url=cfg.openai_base_url or GEMINI_OPENAI_BASE_URL,
            provider_label="gemini",
        )

    if provider == "ollama":
        return OllamaLLMClient(base_url=cfg.ollama_base_url, model=cfg.llm_model)

    raise LLMConfigurationError(f"Unsupported LLM_PROVIDER: {cfg.llm_provider}")
