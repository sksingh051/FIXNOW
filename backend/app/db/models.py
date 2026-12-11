"""SQLAlchemy ORM models for FixIt."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.schemas.common import ManualSource, ManualStatus


def _utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(UTC)


def _new_uuid() -> str:
    """Generate a string UUID primary key."""
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    """Base declarative class for all ORM models."""


class Manual(Base):
    """Ingested or uploaded appliance manual record."""

    __tablename__ = "manuals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    file_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    brand: Mapped[str] = mapped_column(String(100), default="", index=True, nullable=False)
    model: Mapped[str] = mapped_column(String(100), default="", index=True, nullable=False)
    series: Mapped[str] = mapped_column(String(100), default="", index=True, nullable=False)
    device_type: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default=ManualStatus.UPLOADED.value, index=True, nullable=False
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    ocr_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source: Mapped[str] = mapped_column(
        String(20), default=ManualSource.UPLOAD.value, nullable=False
    )
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    owner_id: Mapped[str] = mapped_column(
        String(100), default="demo-user", index=True, nullable=False
    )
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    ingested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    devices: Mapped[list[Device]] = relationship("Device", back_populates="manual")


class Device(Base):
    """User appliance passport entry."""

    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    owner_id: Mapped[str] = mapped_column(
        String(100), default="demo-user", index=True, nullable=False
    )
    nickname: Mapped[str] = mapped_column(String(120), nullable=False)
    device_type: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    brand: Mapped[str] = mapped_column(String(100), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    series: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    manual_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("manuals.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    purchase_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    warranty_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    warranty_expiry: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )

    manual: Mapped[Manual | None] = relationship("Manual", back_populates="devices")
    diagnoses: Mapped[list[Diagnosis]] = relationship(
        "Diagnosis", back_populates="device", cascade="all, delete-orphan"
    )
    conversations: Mapped[list[Conversation]] = relationship(
        "Conversation", back_populates="device", cascade="all, delete-orphan"
    )


class Conversation(Base):
    """Multi-turn diagnostic conversation state for clarification rounds."""

    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    device_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("devices.id", ondelete="CASCADE"), index=True, nullable=False
    )
    clarification_rounds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    messages: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, nullable=False
    )

    device: Mapped[Device] = relationship("Device", back_populates="conversations")


class Diagnosis(Base):
    """Logged diagnostic run including symptoms, retrieved chunks, and final answer."""

    __tablename__ = "diagnoses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    device_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("devices.id", ondelete="CASCADE"), index=True, nullable=False
    )
    conversation_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    user_text: Mapped[str] = mapped_column(Text, nullable=False)
    extracted_symptoms: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    confidence_level: Mapped[str] = mapped_column(String(20), nullable=False)
    answer: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    retrieved_chunk_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    retrieval_scores: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )

    device: Mapped[Device] = relationship("Device", back_populates="diagnoses")
    feedback_entries: Mapped[list[Feedback]] = relationship(
        "Feedback", back_populates="diagnosis", cascade="all, delete-orphan"
    )


class Feedback(Base):
    """User outcome feedback on whether a diagnosis fixed the issue."""

    __tablename__ = "feedback"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    diagnosis_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("diagnoses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    resolved: Mapped[bool] = mapped_column(Boolean, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )

    diagnosis: Mapped[Diagnosis] = relationship("Diagnosis", back_populates="feedback_entries")
