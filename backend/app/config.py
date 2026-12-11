"""Application configuration loaded from environment variables and `.env`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Central configuration for the FixIt backend."""

    model_config = SettingsConfigDict(
        env_file=(str(BACKEND_DIR / ".env"), str(REPO_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "FixIt API"
    debug: bool = False
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Paths & Database
    backend_dir: Path = BACKEND_DIR
    storage_dir: Path = BACKEND_DIR / "storage"
    manuals_raw_dir: Path = BACKEND_DIR / "storage" / "manuals_raw"
    indexes_dir: Path = BACKEND_DIR / "storage" / "indexes"
    data_dir: Path = BACKEND_DIR / "data"
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'storage' / 'fixit.db').as_posix()}"

    # Library & Privacy
    library_mode: Literal["shared", "private"] = "shared"
    demo_user_id: str = "demo-user"

    # LLM Configuration
    llm_provider: Literal["anthropic", "openai", "ollama", "groq", "gemini", "mock"] = "mock"
    llm_model: str = ""
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = ""
    groq_api_key: str = ""
    gemini_api_key: str = ""
    ollama_base_url: str = "http://localhost:11434"
    doc2query_enabled: bool = True

    # Upload & Ingestion Limits
    max_upload_size_mb: int = 30
    max_upload_pages: int = 300
    min_extractable_words: int = 300

    # Retrieval & Pipeline
    embedding_model: str = "BAAI/bge-base-en-v1.5"
    reranker_model: str = "BAAI/bge-reranker-base"
    rerank_score_threshold: float = 0.25
    max_clarification_rounds: int = 2

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        """Allow comma-separated CORS_ORIGINS strings in env files."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def qdrant_path(self) -> Path:
        """Directory used by embedded Qdrant storage."""
        return self.indexes_dir / "qdrant"

    @property
    def bm25_dir(self) -> Path:
        """Directory used for per-manual pickled BM25 indexes."""
        return self.indexes_dir / "bm25"

    @property
    def max_upload_size_bytes(self) -> int:
        """Maximum allowed upload size in bytes."""
        return self.max_upload_size_mb * 1024 * 1024

    def ensure_directories(self) -> None:
        """Create required local storage and data directories if missing."""
        for directory in (
            self.storage_dir,
            self.manuals_raw_dir,
            self.indexes_dir,
            self.qdrant_path,
            self.bm25_dir,
            self.data_dir,
            self.data_dir / "seed_manuals" / "split_ac",
            self.data_dir / "seed_manuals" / "washing_machine",
            self.data_dir / "generic_kb",
            self.data_dir / "eval",
        ):
            directory.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
