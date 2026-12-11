"""Phase 2 tests: PDF parsing, table-row chunking, safety rules, doc2query, and indexing."""

from __future__ import annotations

import hashlib
import json
import pickle
from pathlib import Path

import fitz
import pytest
from qdrant_client import QdrantClient
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.db.models import Manual
from app.db.session import create_db_engine, init_db
from app.ingestion.chunker import chunk_document
from app.ingestion.indexer import COLLECTION_NAME, close_qdrant_clients
from app.ingestion.parser import parse_pdf
from app.ingestion.service import ingest_manual_with_report
from app.llm.mock_client import MockLLMClient
from app.pipeline.safety import classify_safety_level
from app.schemas.common import DeviceType, ManualSource, ManualStatus, SafetyLevel, SectionType
from app.schemas.ingestion import ManualMetadata


class _FakeEmbedder:
    """Fast deterministic embedder for unit tests (avoids downloading 400MB model)."""

    dimension: int = 16

    def _encode(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        raw = [digest[i] / 255.0 for i in range(self.dimension)]
        norm = sum(x * x for x in raw) ** 0.5 or 1.0
        return [x / norm for x in raw]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._encode(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._encode(text)


def _create_sample_manual_pdf(pdf_path: Path) -> None:
    """Create a realistic 2-page PDF with headings, long prose, and a troubleshooting table."""
    doc = fitz.open()

    # Page 1: Safety + Maintenance (long prose to exercise chunking cap/overlap)
    page1 = doc.new_page()
    y = 50
    page1.insert_text((50, y), "Safety Precautions", fontsize=18, fontname="helv")
    y += 28
    safety_text = (
        "Do not attempt to refill refrigerant R32 or open the outdoor unit cover. "
        "Compressor and PCB repairs must only be performed by an authorized technician. "
        "Always check the remote batteries and louver position before calling service."
    )
    page1.insert_textbox(fitz.Rect(50, y, 540, y + 80), safety_text, fontsize=10, fontname="helv")
    y += 95

    page1.insert_text((50, y), "Routine Maintenance", fontsize=18, fontname="helv")
    y += 26
    long_maintenance = " ".join(
        [
            "Clean the washable air filter every two weeks using lukewarm water and mild soap."
            for _ in range(45)
        ]
    )
    page1.insert_textbox(fitz.Rect(50, y, 540, 760), long_maintenance, fontsize=10, fontname="helv")

    # Page 2: Troubleshooting Guide with a bordered table
    page2 = doc.new_page()
    page2.insert_text((50, 50), "Troubleshooting Guide", fontsize=18, fontname="helv")

    rows = [
        ["Problem", "Cause", "Solution"],
        ["AC not cooling", "Dirty air filter", "Clean the air filter and reset power"],
        ["Error CH05", "Indoor PCB fault", "Contact technician to inspect PCB wiring"],
        ["Water leaking", "Blocked drain hose", "Unplug unit and clear the drain hose"],
    ]
    col_x = [50, 190, 340, 545]
    row_y = [90, 125, 165, 205, 245]

    for r_idx, row in enumerate(rows):
        y_top = row_y[r_idx]
        y_bot = row_y[r_idx + 1]
        for c_idx, cell in enumerate(row):
            rect = fitz.Rect(col_x[c_idx], y_top, col_x[c_idx + 1], y_bot)
            page2.draw_rect(rect, color=(0, 0, 0), width=1)
            page2.insert_textbox(
                fitz.Rect(rect.x0 + 4, rect.y0 + 6, rect.x1 - 4, rect.y1 - 4),
                cell,
                fontsize=9,
                fontname="helv",
            )

    doc.save(pdf_path)
    doc.close()


def test_safety_classification_rules() -> None:
    """Safety classifier enforces technician, careful, and safe tiers deterministically."""
    assert (
        classify_safety_level("Refill R32 refrigerant and check compressor")
        == SafetyLevel.TECHNICIAN
    )
    assert classify_safety_level("Replace the drum bearing or PCB board") == SafetyLevel.TECHNICIAN
    assert classify_safety_level("Unplug the unit and flush the drain hose") == SafetyLevel.CAREFUL
    assert (
        classify_safety_level("Check if the remote control mode is set to Cool") == SafetyLevel.SAFE
    )


def test_parser_and_troubleshooting_table_row_chunking(tmp_path: Path) -> None:
    """Parser preserves page numbers/tables and chunker splits troubleshooting rows individually."""
    pdf_path = tmp_path / "sample_ac.pdf"
    _create_sample_manual_pdf(pdf_path)

    parsed = parse_pdf(pdf_path)
    assert parsed.page_count == 2
    assert parsed.ocr_used is False
    assert len(parsed.pages[1].tables) == 1

    metadata = ManualMetadata(
        brand="LG",
        model="LS-Q18YNZA",
        series="DualCool",
        device_type=DeviceType.SPLIT_AC,
    )
    chunks = chunk_document(
        parsed_doc=parsed,
        manual_id="manual-1",
        metadata=metadata,
        source_file="sample_ac.pdf",
    )

    # Should have Safety chunk, >=2 split Maintenance chunks, and 3 individual table-row chunks
    safety_chunks = [c for c in chunks if c.section_type == SectionType.SAFETY]
    maint_chunks = [c for c in chunks if c.section_type == SectionType.MAINTENANCE]
    trouble_chunks = [c for c in chunks if c.section_type == SectionType.TROUBLESHOOTING]

    assert len(safety_chunks) >= 1
    assert safety_chunks[0].safety_level == SafetyLevel.TECHNICIAN
    assert len(maint_chunks) >= 2
    assert all(c.heading == "Routine Maintenance" for c in maint_chunks)

    assert len(trouble_chunks) == 3
    assert all(c.page_no == 2 for c in trouble_chunks)
    assert any(
        "CH05" in c.text and c.safety_level == SafetyLevel.TECHNICIAN for c in trouble_chunks
    )
    assert any(
        "drain hose" in c.text.lower() and c.safety_level == SafetyLevel.CAREFUL
        for c in trouble_chunks
    )


def test_ingest_manual_end_to_end_and_idempotency(tmp_path: Path) -> None:
    """ingest_manual indexes Qdrant + BM25, runs doc2query, and skips duplicate hashes."""
    pdf_path = tmp_path / "lg_dualcool.pdf"
    _create_sample_manual_pdf(pdf_path)

    settings = Settings(
        storage_dir=tmp_path / "storage",
        manuals_raw_dir=tmp_path / "storage" / "manuals_raw",
        indexes_dir=tmp_path / "storage" / "indexes",
        data_dir=tmp_path / "data",
        database_url=f"sqlite:///{(tmp_path / 'storage' / 'test.db').as_posix()}",
        min_extractable_words=50,
    )
    settings.ensure_directories()
    engine = create_db_engine(settings.database_url)
    init_db(engine)
    SessionTesting = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    metadata = ManualMetadata(
        brand="LG",
        model="LS-Q18YNZA",
        series="DualCool",
        device_type=DeviceType.SPLIT_AC,
        source_url="https://example.com/lg-manual.pdf",
    )

    try:
        with SessionTesting() as db:
            report1 = ingest_manual_with_report(
                file_path=pdf_path,
                metadata=metadata,
                source=ManualSource.SEED,
                db=db,
                settings=settings,
                llm_client=MockLLMClient(),
                embedder=_FakeEmbedder(),
            )
            assert report1.status == ManualStatus.READY.value
            assert report1.skipped_duplicate is False
            assert report1.chunk_count >= 5
            assert report1.chunks_by_section.get("troubleshooting") == 3

            # Verify DB row
            manual = db.query(Manual).filter(Manual.id == report1.manual_id).one()
            assert manual.status == ManualStatus.READY.value
            assert manual.chunk_count == report1.chunk_count

            # Verify BM25 pickle exists and includes doc2query on troubleshooting chunks
            bm25_path = settings.bm25_dir / f"{manual.id}.pkl"
            assert bm25_path.exists()
            with bm25_path.open("rb") as f:
                bm25_data = pickle.load(f)
            assert len(bm25_data["records"]) == report1.chunk_count
            trouble_records = [
                r for r in bm25_data["records"] if r["section_type"] == "troubleshooting"
            ]
            assert len(trouble_records) == 3
            assert all(len(r["doc2query"]) >= 1 for r in trouble_records)

            # Verify Qdrant points count & metadata payload
            close_qdrant_clients()
            qdrant = QdrantClient(path=str(settings.qdrant_path))
            count_result = qdrant.count(collection_name=COLLECTION_NAME)
            assert count_result.count == report1.chunk_count
            qdrant.close()

            # Second call with same PDF must be idempotent
            report2 = ingest_manual_with_report(
                file_path=pdf_path,
                metadata=metadata,
                source=ManualSource.UPLOAD,
                db=db,
                settings=settings,
                llm_client=MockLLMClient(),
                embedder=_FakeEmbedder(),
            )
            assert report2.skipped_duplicate is True
            assert report2.manual_id == report1.manual_id
    finally:
        close_qdrant_clients()


def test_ingest_manual_ocr_hook_and_too_few_words_failure(tmp_path: Path) -> None:
    """Blank pages invoke OCR hook and documents under word threshold fail cleanly."""
    blank_pdf = tmp_path / "scanned.pdf"
    doc = fitz.open()
    doc.new_page()  # blank page with 0 text
    doc.save(blank_pdf)
    doc.close()

    settings = Settings(
        storage_dir=tmp_path / "storage",
        manuals_raw_dir=tmp_path / "storage" / "manuals_raw",
        indexes_dir=tmp_path / "storage" / "indexes",
        data_dir=tmp_path / "data",
        database_url=f"sqlite:///{(tmp_path / 'storage' / 'ocr.db').as_posix()}",
        min_extractable_words=100,
    )
    settings.ensure_directories()
    engine = create_db_engine(settings.database_url)
    init_db(engine)
    SessionTesting = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    try:
        with SessionTesting() as db:
            # OCR returns too few words -> fails with "Could not read this document"
            with pytest.raises(ValueError, match="Could not read this document"):
                ingest_manual_with_report(
                    file_path=blank_pdf,
                    metadata=ManualMetadata(
                        brand="Samsung", model="WW80", device_type=DeviceType.WASHING_MACHINE
                    ),
                    source=ManualSource.UPLOAD,
                    db=db,
                    settings=settings,
                    llm_client=MockLLMClient(),
                    embedder=_FakeEmbedder(),
                    ocr_fn=lambda _p, _i: "too short",
                )
            failed_manual = db.query(Manual).first()
            assert failed_manual is not None
            assert failed_manual.status == ManualStatus.FAILED.value
            assert failed_manual.ocr_used is True
            assert failed_manual.error_message == "Could not read this document"

        # Now test when OCR recovers sufficient text
        ocr_ok_pdf = tmp_path / "scanned_ok.pdf"
        doc2 = fitz.open()
        doc2.new_page()
        doc2.save(ocr_ok_pdf)
        doc2.close()

        long_ocr_text = "Troubleshooting\n" + " ".join(["Check drain pump filter."] * 40)
        with SessionTesting() as db:
            report = ingest_manual_with_report(
                file_path=ocr_ok_pdf,
                metadata=ManualMetadata(
                    brand="Samsung", model="WW80", device_type=DeviceType.WASHING_MACHINE
                ),
                source=ManualSource.UPLOAD,
                db=db,
                settings=settings,
                llm_client=MockLLMClient(),
                embedder=_FakeEmbedder(),
                ocr_fn=lambda _p, _i: long_ocr_text,
            )
            assert report.status == ManualStatus.READY.value
            assert report.ocr_used is True
    finally:
        close_qdrant_clients()


def test_seed_manifest_loading(tmp_path: Path) -> None:
    """Manifest JSON drives seed ingestion via the same ingest_manual code path."""
    pdf_path = tmp_path / "seed_wm.pdf"
    _create_sample_manual_pdf(pdf_path)

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            [
                {
                    "file": str(pdf_path),
                    "brand": "Bosch",
                    "model": "WAJ2416SIN",
                    "series": "Serie 4",
                    "device_type": "washing_machine",
                    "source_url": "",
                }
            ]
        ),
        encoding="utf-8",
    )

    settings = Settings(
        storage_dir=tmp_path / "storage",
        manuals_raw_dir=tmp_path / "storage" / "manuals_raw",
        indexes_dir=tmp_path / "storage" / "indexes",
        data_dir=tmp_path / "data",
        database_url=f"sqlite:///{(tmp_path / 'storage' / 'seed.db').as_posix()}",
        min_extractable_words=50,
    )
    settings.ensure_directories()
    engine = create_db_engine(settings.database_url)
    init_db(engine)
    SessionTesting = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    try:
        entries = json.loads(manifest_path.read_text(encoding="utf-8"))
        with SessionTesting() as db:
            for entry in entries:
                report = ingest_manual_with_report(
                    file_path=Path(entry["file"]),
                    metadata=ManualMetadata(
                        brand=entry["brand"],
                        model=entry["model"],
                        series=entry["series"],
                        device_type=DeviceType(entry["device_type"]),
                    ),
                    source=ManualSource.SEED,
                    db=db,
                    settings=settings,
                    llm_client=MockLLMClient(),
                    embedder=_FakeEmbedder(),
                )
                assert report.status == ManualStatus.READY.value
                row = db.query(Manual).filter(Manual.id == report.manual_id).one()
                assert row.source == ManualSource.SEED.value
                assert row.brand == "Bosch"
    finally:
        close_qdrant_clients()
