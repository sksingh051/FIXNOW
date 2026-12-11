"""Shared enums and core Pydantic schemas used across FixIt."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel


class DeviceType(StrEnum):
    """Supported appliance categories in the MVP."""

    SPLIT_AC = "split_ac"
    WASHING_MACHINE = "washing_machine"


class ManualStatus(StrEnum):
    """Lifecycle states for manual ingestion."""

    UPLOADED = "uploaded"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    PARSING = "parsing"
    CHUNKING = "chunking"
    GENERATING_QUESTIONS = "generating_questions"
    INDEXING = "indexing"
    READY = "ready"
    FAILED = "failed"


class ManualSource(StrEnum):
    """Origin of a manual record."""

    SEED = "seed"
    UPLOAD = "upload"
    GENERIC_KB = "generic_kb"


class SectionType(StrEnum):
    """Classified section type of a manual chunk."""

    SETUP = "setup"
    OPERATION = "operation"
    TROUBLESHOOTING = "troubleshooting"
    MAINTENANCE = "maintenance"
    SAFETY = "safety"
    SPECS = "specs"


class SafetyLevel(StrEnum):
    """Safety tier attached to chunks and repair steps."""

    SAFE = "safe"
    CAREFUL = "careful"
    TECHNICIAN = "technician"


class ConfidenceLevel(StrEnum):
    """Resolution confidence level for a diagnosis."""

    EXACT = "exact"
    SIMILAR = "similar"
    GENERIC = "generic"


class HealthResponse(BaseModel):
    """Health check response payload."""

    status: str
    app: str
    database: str
    llm_provider: str
    library_mode: str
