"""Draft evaluation queries (`data/eval/queries.jsonl`) from indexed manuals."""

from __future__ import annotations

import json
import pickle
import re
import sys
from pathlib import Path

from pydantic import BaseModel, Field

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.db.models import Manual  # noqa: E402
from app.db.session import SessionLocal, init_db  # noqa: E402
from app.llm.base import LLMGenerationError  # noqa: E402
from app.llm.factory import create_llm_client  # noqa: E402


class _DraftQueryOutput(BaseModel):
    query: str = Field(..., min_length=5)


def _fallback_query_from_record(record: dict) -> str:
    heading = (record.get("heading") or "").strip()
    doc2query = record.get("doc2query") or []
    if doc2query:
        return str(doc2query[0])
    device = record.get("device_type", "appliance").replace("_", " ")
    if heading:
        return f"My {device} has an issue with {heading.lower()}, how do I fix it?"
    snippet = " ".join(str(record.get("text", "")).split()[:12])
    return f"Help with {device}: {snippet}"


def draft_eval_queries(
    output_path: Path | None = None,
    per_category_target: int = 32,
    error_code_target: int = 10,
) -> Path:
    """Generate a draft `data/eval/queries.jsonl` file from indexed chunks for manual review."""
    settings = get_settings()
    settings.ensure_directories()
    init_db()

    target = output_path or (settings.data_dir / "eval" / "queries.jsonl")
    target.parent.mkdir(parents=True, exist_ok=True)
    llm = create_llm_client(settings)

    queries: list[dict] = []
    counts_by_cat: dict[str, int] = {"split_ac": 0, "washing_machine": 0}
    error_code_count = 0

    with SessionLocal() as db:
        manuals = db.query(Manual).filter(Manual.status == "ready").all()
        for manual in manuals:
            pkl_path = settings.bm25_dir / f"{manual.id}.pkl"
            if not pkl_path.exists():
                continue
            with pkl_path.open("rb") as f:
                data = pickle.load(f)

            for record in data.get("records", []):
                cat = record.get("device_type", "split_ac")
                if counts_by_cat.get(cat, 0) >= per_category_target:
                    continue

                has_code = bool(re.search(r"\b[A-Z]{1,3}\d{1,3}\b", record.get("text", "")))
                query_text = _fallback_query_from_record(record)
                if settings.llm_provider != "mock":
                    try:
                        out = llm.generate_json(
                            system="Rewrite this manual chunk into one natural homeowner troubleshooting question.",
                            user=record.get("text", "")[:700],
                            schema=_DraftQueryOutput,
                        )
                        query_text = out.query.strip()
                    except LLMGenerationError:
                        pass

                queries.append(
                    {
                        "query": query_text,
                        "device_model": manual.model,
                        "device_type": cat,
                        "manual_id": manual.id,
                        "expected_chunk_ids": [record["chunk_id"]],
                        "expected_pages": [record["page_no"]],
                        "has_error_code": has_code,
                    }
                )
                counts_by_cat[cat] = counts_by_cat.get(cat, 0) + 1
                if has_code:
                    error_code_count += 1

    # Top up synthetic error-code queries if manuals did not provide enough
    synthetic_codes = [
        ("My split AC display shows CH05 and stopped cooling", "split_ac", "CH05"),
        ("Washing machine stopped with OE error code", "washing_machine", "OE"),
        ("Washer showing UE unbalanced load error", "washing_machine", "UE"),
        ("Split AC blinking E1 error on indoor panel", "split_ac", "E1"),
        ("Washing machine won't fill and shows 4E code", "washing_machine", "4E"),
        ("Washer door won't open and shows dE error", "washing_machine", "dE"),
        ("AC indoor unit shows F1 sensor error", "split_ac", "F1"),
        ("Washing machine displays E2 drain fault", "washing_machine", "E2"),
        ("Split AC showing P0 outdoor unit error", "split_ac", "P0"),
        ("Washer showing SUD error mid-cycle", "washing_machine", "SUD"),
    ]
    for text, cat, code in synthetic_codes:
        if error_code_count >= error_code_target:
            break
        queries.append(
            {
                "query": text,
                "device_model": f"Generic {cat.replace('_', ' ').title()}",
                "device_type": cat,
                "expected_chunk_ids": [],
                "expected_pages": [],
                "has_error_code": True,
                "error_code": code,
            }
        )
        error_code_count += 1

    with target.open("w", encoding="utf-8") as f:
        for item in queries:
            f.write(json.dumps(item) + "\n")

    print(f"Drafted {len(queries)} evaluation queries to {target}")
    return target


if __name__ == "__main__":
    draft_eval_queries()
