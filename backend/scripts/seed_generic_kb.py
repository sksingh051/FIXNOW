"""Load generic KB JSON files into SQLite, Qdrant, and BM25 through the shared indexers."""

from __future__ import annotations

import hashlib
import json
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings, get_settings  # noqa: E402
from app.db.models import Manual  # noqa: E402
from app.db.session import SessionLocal, init_db  # noqa: E402
from app.ingestion.indexer import (  # noqa: E402
    TextEmbedder,
    close_qdrant_clients,
    get_embedder,
    index_chunks_qdrant,
    save_bm25_index,
)
from app.pipeline.safety import classify_safety_level  # noqa: E402
from app.schemas.common import DeviceType, ManualSource, ManualStatus, SafetyLevel, SectionType  # noqa: E402
from app.schemas.ingestion import ManualChunk  # noqa: E402

_SAFETY_ORDER = {
    SafetyLevel.SAFE: 0,
    SafetyLevel.CAREFUL: 1,
    SafetyLevel.TECHNICIAN: 2,
}


def _highest_safety(levels: list[SafetyLevel]) -> SafetyLevel:
    if not levels:
        return SafetyLevel.SAFE
    return max(levels, key=lambda lvl: _SAFETY_ORDER[lvl])


def seed_generic_kb(
    db: Session | None = None,
    settings: Settings | None = None,
    embedder: TextEmbedder | None = None,
) -> dict[str, str]:
    """Seed generic KB JSON files into the same Qdrant + BM25 hybrid retrieval stores."""
    cfg = settings or get_settings()
    cfg.ensure_directories()
    owns_session = db is None
    session = db if db is not None else SessionLocal()
    active_embedder = embedder if embedder is not None else get_embedder(cfg.embedding_model)

    seeded_ids: dict[str, str] = {}
    try:
        for device_type in (DeviceType.SPLIT_AC, DeviceType.WASHING_MACHINE):
            kb_path = cfg.data_dir / "generic_kb" / f"{device_type.value}.json"
            if not kb_path.exists():
                continue

            raw_bytes = kb_path.read_bytes()
            file_hash = hashlib.sha256(raw_bytes).hexdigest()

            existing = session.query(Manual).filter(Manual.file_hash == file_hash).first()
            if (
                existing is not None
                and existing.status == ManualStatus.READY.value
                and (cfg.bm25_dir / f"{existing.id}.pkl").exists()
            ):
                seeded_ids[device_type.value] = existing.id
                continue

            entries = json.loads(raw_bytes.decode("utf-8"))
            manual = existing or Manual(
                file_hash=file_hash,
                original_filename=kb_path.name,
                brand="Generic",
                model=f"Generic {device_type.value.replace('_', ' ').title()}",
                series="Generic KB",
                device_type=device_type.value,
                page_count=1,
                status=ManualStatus.INDEXING.value,
                ocr_used=False,
                source=ManualSource.GENERIC_KB.value,
                owner_id=cfg.demo_user_id,
            )
            if existing is None:
                session.add(manual)
                session.commit()
                session.refresh(manual)

            chunks: list[ManualChunk] = []
            for idx, entry in enumerate(entries, start=1):
                symptom = entry["symptom"]
                causes = "; ".join(entry.get("likely_causes", []))
                steps_lines = []
                step_levels: list[SafetyLevel] = []
                for step_num, step in enumerate(entry.get("steps", []), start=1):
                    step_text = step["text"]
                    declared = SafetyLevel(step.get("safety", "safe"))
                    rule_level = classify_safety_level(step_text)
                    effective = _highest_safety([declared, rule_level])
                    step_levels.append(effective)
                    steps_lines.append(f"{step_num}. [{effective.value}] {step_text}")

                chunk_text = (
                    f"Symptom: {symptom}\n"
                    f"Likely Causes: {causes}\n"
                    f"Guidance:\n" + "\n".join(steps_lines)
                )
                chunks.append(
                    ManualChunk(
                        chunk_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{manual.id}:{idx}")),
                        manual_id=manual.id,
                        brand="Generic",
                        model=manual.model,
                        series="Generic KB",
                        device_type=device_type.value,
                        section_type=SectionType.TROUBLESHOOTING,
                        page_no=idx,
                        safety_level=_highest_safety(step_levels),
                        source_file=kb_path.name,
                        heading=symptom,
                        text=chunk_text,
                        doc2query=[symptom],
                    )
                )

            index_chunks_qdrant(chunks, qdrant_path=cfg.qdrant_path, embedder=active_embedder)
            save_bm25_index(chunks, bm25_dir=cfg.bm25_dir, manual_id=manual.id)

            manual.chunk_count = len(chunks)
            manual.page_count = len(chunks)
            manual.status = ManualStatus.READY.value
            manual.ingested_at = datetime.now(UTC)
            session.commit()
            seeded_ids[device_type.value] = manual.id
            print(f"[GenericKB] seeded {device_type.value}: manual_id={manual.id} chunks={len(chunks)}")
    finally:
        if owns_session:
            session.close()

    return seeded_ids


if __name__ == "__main__":
    init_db()
    seed_generic_kb()
    close_qdrant_clients()
