"""Seed manual ingestion CLI reading `data/manifest.json`."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.db.session import init_db  # noqa: E402
from app.ingestion.indexer import close_qdrant_clients  # noqa: E402
from app.ingestion.service import ingest_manual_with_report  # noqa: E402
from app.schemas.common import DeviceType, ManualSource  # noqa: E402
from app.schemas.ingestion import ManualMetadata  # noqa: E402


def run_seed_ingestion(manifest_path: Path | None = None) -> int:
    """Ingest all seed manuals listed in `data/manifest.json`."""
    settings = get_settings()
    settings.ensure_directories()
    init_db()

    target_manifest = manifest_path or (settings.data_dir / "manifest.json")
    if not target_manifest.exists():
        print(f"Manifest not found: {target_manifest}")
        return 1

    entries = json.loads(target_manifest.read_text(encoding="utf-8"))
    if not entries:
        print(
            "No seed manuals listed in data/manifest.json. "
            "Add PDFs under data/seed_manuals/ and register them in data/manifest.json."
        )
        return 0

    total_chunks = 0
    processed = 0
    for entry in entries:
        rel_file = entry["file"]
        pdf_path = Path(rel_file)
        if not pdf_path.is_absolute():
            candidate_seed = settings.data_dir / "seed_manuals" / rel_file
            candidate_data = settings.data_dir / rel_file
            pdf_path = candidate_seed if candidate_seed.exists() else candidate_data

        metadata = ManualMetadata(
            brand=entry.get("brand", ""),
            model=entry.get("model", ""),
            series=entry.get("series", ""),
            device_type=DeviceType(entry.get("device_type", "split_ac")),
            source_url=entry.get("source_url") or None,
        )
        report = ingest_manual_with_report(
            file_path=pdf_path,
            metadata=metadata,
            source=ManualSource.SEED,
            settings=settings,
        )
        processed += 1
        total_chunks += report.chunk_count

    close_qdrant_clients()
    print(f"Seed ingestion complete: {processed} manual(s), {total_chunks} total chunk(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_seed_ingestion())
