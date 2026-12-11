"""Phase 1 tests: config, database models, LLM abstraction, and health endpoint."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import inspect
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.db.models import Conversation, Device, Diagnosis, Feedback, Manual
from app.db.session import create_db_engine, init_db
from app.llm import (
    AnthropicLLMClient,
    LLMClient,
    LLMConfigurationError,
    LLMGenerationError,
    MockLLMClient,
    OllamaLLMClient,
    OpenAILLMClient,
    create_llm_client,
)
from app.main import create_app
from app.schemas.common import DeviceType, ManualSource, ManualStatus


class _SampleOutput(BaseModel):
    symptoms: list[str]
    error_code: str | None = None


def test_settings_defaults_and_directories(tmp_path: Path) -> None:
    """Settings expose expected defaults and create storage/data folders."""
    settings = Settings(
        storage_dir=tmp_path / "storage",
        manuals_raw_dir=tmp_path / "storage" / "manuals_raw",
        indexes_dir=tmp_path / "storage" / "indexes",
        data_dir=tmp_path / "data",
        database_url=f"sqlite:///{(tmp_path / 'storage' / 'test.db').as_posix()}",
    )
    settings.ensure_directories()

    assert settings.library_mode == "shared"
    assert settings.max_upload_size_bytes == 30 * 1024 * 1024
    assert settings.qdrant_path.exists()
    assert settings.bm25_dir.exists()
    assert (settings.data_dir / "seed_manuals" / "split_ac").exists()
    assert (settings.data_dir / "seed_manuals" / "washing_machine").exists()


def test_database_tables_and_relationships(tmp_path: Path) -> None:
    """All core tables initialize and enforce relational links."""
    db_path = tmp_path / "fixit_test.db"
    test_engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    init_db(test_engine)

    table_names = set(inspect(test_engine).get_table_names())
    assert {"manuals", "devices", "conversations", "diagnoses", "feedback"}.issubset(table_names)

    SessionTesting = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)
    with SessionTesting() as db:  # type: Session
        manual = Manual(
            file_hash="abc123hash",
            original_filename="lg_ac.pdf",
            brand="LG",
            model="LS-Q18YNZA",
            series="DualCool",
            device_type=DeviceType.SPLIT_AC.value,
            page_count=40,
            status=ManualStatus.READY.value,
            source=ManualSource.SEED.value,
            chunk_count=25,
        )
        db.add(manual)
        db.flush()

        device = Device(
            nickname="Bedroom AC",
            device_type=DeviceType.SPLIT_AC.value,
            brand="LG",
            model="LS-Q18YNZA",
            series="DualCool",
            manual_id=manual.id,
            purchase_date=date(2025, 1, 15),
            warranty_months=12,
            warranty_expiry=date(2026, 1, 15),
        )
        db.add(device)
        db.flush()

        convo = Conversation(
            device_id=device.id,
            clarification_rounds=0,
            messages=[{"role": "user", "content": "AC blowing warm air"}],
        )
        db.add(convo)
        db.flush()

        diagnosis = Diagnosis(
            device_id=device.id,
            conversation_id=convo.id,
            user_text="AC blowing warm air",
            extracted_symptoms={"symptoms": ["blowing warm air"], "error_code": None},
            confidence_level="exact",
            answer={"summary": "Clean filter", "steps": []},
            retrieved_chunk_ids=["chunk-1"],
            retrieval_scores=[{"chunk_id": "chunk-1", "rerank_score": 0.91}],
        )
        db.add(diagnosis)
        db.flush()

        feedback = Feedback(diagnosis_id=diagnosis.id, resolved=True, comment="Filter was dusty")
        db.add(feedback)
        db.commit()

        db.refresh(device)
        assert device.manual is not None
        assert device.manual.file_hash == "abc123hash"
        assert len(device.diagnoses) == 1
        assert device.diagnoses[0].feedback_entries[0].resolved is True


def test_mock_llm_client_json_retry_and_protocol() -> None:
    """MockLLMClient satisfies LLMClient protocol and retries invalid JSON up to 2 times."""
    client = MockLLMClient(
        queued_responses=[
            "not valid json",
            '```json\n{"symptoms": ["wrong"]\n```',  # malformed closing brace
            '```json\n{"symptoms": ["water leaking"], "error_code": "CH05"}\n```',
        ]
    )
    assert isinstance(client, LLMClient)

    parsed = client.generate_json(
        system="Extract symptoms",
        user="AC is leaking water and showing CH05",
        schema=_SampleOutput,
    )
    assert parsed.symptoms == ["water leaking"]
    assert parsed.error_code == "CH05"
    assert len(client.calls) == 3


def test_mock_llm_client_raises_after_exhausting_retries() -> None:
    """generate_json raises LLMGenerationError after 3 invalid attempts."""
    client = MockLLMClient(queued_responses=["bad1", "bad2", "bad3"])
    with pytest.raises(LLMGenerationError):
        client.generate_json(system="sys", user="usr", schema=_SampleOutput)


def test_llm_factory_selects_providers_and_validates_config() -> None:
    """Factory creates configured provider clients and validates required credentials."""
    mock_client = create_llm_client(Settings(llm_provider="mock"))
    assert isinstance(mock_client, MockLLMClient)

    groq_client = create_llm_client(
        Settings(llm_provider="groq", groq_api_key="gsk_test", llm_model="llama-3.3-70b-versatile")
    )
    assert isinstance(groq_client, OpenAILLMClient)
    assert groq_client.provider_label == "groq"

    gemini_client = create_llm_client(
        Settings(llm_provider="gemini", gemini_api_key="gem_test", llm_model="gemini-2.5-flash")
    )
    assert isinstance(gemini_client, OpenAILLMClient)
    assert gemini_client.provider_label == "gemini"

    ollama_client = create_llm_client(Settings(llm_provider="ollama", llm_model="llama3.2"))
    assert isinstance(ollama_client, OllamaLLMClient)

    anthropic_client = create_llm_client(
        Settings(
            llm_provider="anthropic", anthropic_api_key="ant_test", llm_model="claude-3-5-sonnet"
        )
    )
    assert isinstance(anthropic_client, AnthropicLLMClient)

    with pytest.raises(LLMConfigurationError):
        create_llm_client(
            Settings(llm_provider="openai", openai_api_key="", llm_model="gpt-4o-mini")
        )


def test_health_endpoint(tmp_path: Path) -> None:
    """GET /health returns 200 with ok status and database check."""
    test_settings = Settings(
        llm_provider="mock",
        library_mode="shared",
        storage_dir=tmp_path / "storage",
        manuals_raw_dir=tmp_path / "storage" / "manuals_raw",
        indexes_dir=tmp_path / "storage" / "indexes",
        data_dir=tmp_path / "data",
        database_url=f"sqlite:///{(tmp_path / 'storage' / 'health.db').as_posix()}",
    )
    app = create_app(test_settings)
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["database"] == "ok"
        assert body["llm_provider"] == "mock"
        assert body["library_mode"] == "shared"
