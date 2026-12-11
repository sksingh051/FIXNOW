"""Reusable manual ingestion service shared by seed scripts and user uploads."""

from __future__ import annotations

import hashlib
import shutil
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import Manual
from app.db.session import SessionLocal
from app.ingestion.chunker import chunk_document
from app.ingestion.doc2query import enrich_troubleshooting_chunks
from app.ingestion.indexer import (
    TextEmbedder,
    get_embedder,
    index_chunks_qdrant,
    save_bm25_index,
)
from app.ingestion.parser import parse_pdf
from app.llm.base import LLMClient
from app.llm.factory import create_llm_client
from app.schemas.common import ManualSource, ManualStatus
from app.schemas.ingestion import IngestionReport, ManualMetadata


def compute_file_sha256(file_path: Path) -> str:
    """Compute hex SHA-256 digest of a file."""
    hasher = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _set_manual_status(db: Session, manual: Manual, status: ManualStatus) -> None:
    manual.status = status.value
    db.commit()


def _print_ingestion_report(report: IngestionReport) -> None:
    sections_summary = ", ".join(
        f"{section}={count}" for section, count in sorted(report.chunks_by_section.items())
    )
    print(
        f"[Ingestion] manual_id={report.manual_id} file={report.original_filename} "
        f"status={report.status} skipped={report.skipped_duplicate} "
        f"pages={report.page_count} ocr={report.ocr_used} "
        f"chunks={report.chunk_count} ({sections_summary or 'none'})"
    )


def ingest_manual_with_report(
    file_path: Path,
    metadata: ManualMetadata,
    source: ManualSource | str = ManualSource.SEED,
    *,
    db: Session | None = None,
    settings: Settings | None = None,
    llm_client: LLMClient | None = None,
    embedder: TextEmbedder | None = None,
    existing_manual_id: str | None = None,
    ocr_fn: Callable[[Path, int], str] | None = None,
    min_extractable_words: int | None = None,
) -> IngestionReport:
    """Ingest a PDF manual into SQLite, Qdrant, and BM25, returning a structured report."""
    cfg = settings or get_settings()
    cfg.ensure_directories()

    owns_session = db is None
    session = db if db is not None else SessionLocal()

    try:
        source_enum = ManualSource(source) if isinstance(source, str) else source
        resolved_path = Path(file_path)
        file_hash = compute_file_sha256(resolved_path)

        existing = session.query(Manual).filter(Manual.file_hash == file_hash).first()
        if (
            existing is not None
            and existing.id != existing_manual_id
            and existing.status == ManualStatus.READY.value
            and (cfg.bm25_dir / f"{existing.id}.pkl").exists()
        ):
            report = IngestionReport(
                manual_id=existing.id,
                original_filename=existing.original_filename,
                status=existing.status,
                skipped_duplicate=True,
                ocr_used=existing.ocr_used,
                page_count=existing.page_count,
                chunk_count=existing.chunk_count,
            )
            _print_ingestion_report(report)
            return report

        manual: Manual | None = None
        if existing_manual_id is not None:
            manual = session.query(Manual).filter(Manual.id == existing_manual_id).first()
            if manual is None:
                raise ValueError(f"Manual not found for existing_manual_id={existing_manual_id}")
            manual.brand = metadata.brand
            manual.model = metadata.model
            manual.series = metadata.series
            manual.device_type = metadata.device_type.value
            manual.source_url = metadata.source_url
            manual.error_message = None
            session.commit()
        elif existing is not None:
            manual = existing
            manual.brand = metadata.brand
            manual.model = metadata.model
            manual.series = metadata.series
            manual.device_type = metadata.device_type.value
            manual.source_url = metadata.source_url
            manual.error_message = None
            session.commit()
        else:
            manual = Manual(
                file_hash=file_hash,
                original_filename=resolved_path.name,
                brand=metadata.brand,
                model=metadata.model,
                series=metadata.series,
                device_type=metadata.device_type.value,
                status=ManualStatus.UPLOADED.value,
                source=source_enum.value,
                source_url=metadata.source_url,
                owner_id=metadata.owner_id,
            )
            session.add(manual)
            session.commit()
            session.refresh(manual)

        raw_dest = cfg.manuals_raw_dir / f"{manual.id}.pdf"
        if resolved_path.resolve() != raw_dest.resolve():
            shutil.copy2(resolved_path, raw_dest)

        try:
            _set_manual_status(session, manual, ManualStatus.PARSING)
            parsed_doc = parse_pdf(raw_dest, ocr_fn=ocr_fn)
            manual.page_count = parsed_doc.page_count
            manual.ocr_used = parsed_doc.ocr_used

            required_words = (
                min_extractable_words
                if min_extractable_words is not None
                else cfg.min_extractable_words
            )
            if parsed_doc.word_count < required_words:
                raise ValueError("Could not read this document")

            _set_manual_status(session, manual, ManualStatus.CHUNKING)
            active_llm = llm_client if llm_client is not None else create_llm_client(cfg)
            chunks = chunk_document(
                parsed_doc=parsed_doc,
                manual_id=manual.id,
                metadata=metadata,
                source_file=manual.original_filename,
                llm_client=active_llm,
            )
            if not chunks:
                raise ValueError("Could not read this document")

            _set_manual_status(session, manual, ManualStatus.GENERATING_QUESTIONS)
            chunks = enrich_troubleshooting_chunks(
                chunks,
                llm_client=active_llm,
                enabled=cfg.doc2query_enabled,
            )

            _set_manual_status(session, manual, ManualStatus.INDEXING)
            active_embedder = (
                embedder if embedder is not None else get_embedder(cfg.embedding_model)
            )
            index_chunks_qdrant(chunks, qdrant_path=cfg.qdrant_path, embedder=active_embedder)
            save_bm25_index(chunks, bm25_dir=cfg.bm25_dir, manual_id=manual.id)

            manual.chunk_count = len(chunks)
            manual.status = ManualStatus.READY.value
            manual.error_message = None
            manual.ingested_at = datetime.now(UTC)
            session.commit()

            section_counts = dict(Counter(chunk.section_type.value for chunk in chunks))
            report = IngestionReport(
                manual_id=manual.id,
                original_filename=manual.original_filename,
                status=manual.status,
                skipped_duplicate=False,
                ocr_used=manual.ocr_used,
                page_count=manual.page_count,
                chunk_count=manual.chunk_count,
                chunks_by_section=section_counts,
            )
            _print_ingestion_report(report)
            return report

        except Exception as exc:
            manual.status = ManualStatus.FAILED.value
            manual.error_message = str(exc)
            session.commit()
            raise
    finally:
        if owns_session:
            session.close()


def ingest_manual(
    file_path: Path | str,
    metadata: ManualMetadata,
    source: ManualSource | str = ManualSource.SEED,
    *,
    db: Session | None = None,
    settings: Settings | None = None,
    llm_client: LLMClient | None = None,
    embedder: TextEmbedder | None = None,
    existing_manual_id: str | None = None,
    ocr_fn: Callable[[Path, int], str] | None = None,
    min_extractable_words: int | None = None,
) -> str:
    """Single reusable ingestion path for both seed manuals and user uploads."""
    report = ingest_manual_with_report(
        file_path=Path(file_path),
        metadata=metadata,
        source=source,
        db=db,
        settings=settings,
        llm_client=llm_client,
        embedder=embedder,
        existing_manual_id=existing_manual_id,
        ocr_fn=ocr_fn,
        min_extractable_words=min_extractable_words,
    )
    return report.manual_id
