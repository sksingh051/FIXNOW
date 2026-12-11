"""Run retrieval benchmark across BM25, Dense, Hybrid (RRF), and Hybrid+Rerank."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.db.models import Manual  # noqa: E402
from app.db.session import SessionLocal, init_db  # noqa: E402
from app.ingestion.indexer import close_qdrant_clients  # noqa: E402
from app.retrieval.hybrid import retrieve_chunks  # noqa: E402
from app.schemas.retrieval import RetrievalMode  # noqa: E402

EVAL_MODES: tuple[RetrievalMode, ...] = ("bm25_only", "dense_only", "hybrid", "hybrid_rerank")


def _is_hit(chunk_id: str, page_no: int, expected_ids: set[str], expected_pages: set[int]) -> bool:
    if expected_ids:
        return chunk_id in expected_ids
    if expected_pages:
        return page_no in expected_pages
    return False


def run_evaluation(
    queries_path: Path | None = None,
    output_path: Path | None = None,
) -> dict:
    """Evaluate all retrieval stages on `data/eval/queries.jsonl` and save `results.json`."""
    settings = get_settings()
    settings.ensure_directories()
    init_db()

    q_path = queries_path or (settings.data_dir / "eval" / "queries.jsonl")
    out_path = output_path or (settings.data_dir / "eval" / "results.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if not q_path.exists():
        raise FileNotFoundError(
            f"Evaluation queries file not found: {q_path}. Run scripts/draft_eval_queries.py first."
        )

    queries = [
        json.loads(line)
        for line in q_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    with SessionLocal() as db:
        model_to_manual_id = {
            m.model.lower(): m.id
            for m in db.query(Manual).filter(Manual.status == "ready").all()
            if m.model
        }

    metrics_by_mode: dict[str, dict[str, float]] = {}

    for mode in EVAL_MODES:
        r1 = r3 = r5 = mrr = 0.0
        evaluated = 0

        for item in queries:
            expected_ids = set(item.get("expected_chunk_ids", []))
            expected_pages = set(item.get("expected_pages", []))
            if not expected_ids and not expected_pages:
                continue

            evaluated += 1
            manual_ids = None
            if item.get("manual_id"):
                manual_ids = [item["manual_id"]]
            elif item.get("device_model"):
                matched_id = model_to_manual_id.get(item["device_model"].lower())
                if matched_id:
                    manual_ids = [matched_id]

            results = retrieve_chunks(
                bm25_query=item["query"],
                dense_query=item["query"],
                mode=mode,
                manual_ids=manual_ids,
                device_type=item.get("device_type"),
                top_k=5,
                settings=settings,
            )

            hit_ranks = [
                idx
                for idx, ch in enumerate(results[:5], start=1)
                if _is_hit(ch.chunk_id, ch.page_no, expected_ids, expected_pages)
            ]
            if hit_ranks:
                first_rank = hit_ranks[0]
                if first_rank <= 1:
                    r1 += 1.0
                if first_rank <= 3:
                    r3 += 1.0
                if first_rank <= 5:
                    r5 += 1.0
                mrr += 1.0 / first_rank

        denom = float(evaluated) if evaluated > 0 else 1.0
        metrics_by_mode[mode] = {
            "queries_evaluated": evaluated,
            "recall_at_1": round(r1 / denom, 4),
            "recall_at_3": round(r3 / denom, 4),
            "recall_at_5": round(r5 / denom, 4),
            "mrr": round(mrr / denom, 4),
        }

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "total_queries": len(queries),
        "modes": metrics_by_mode,
    }
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("\nRetrieval Evaluation Results")
    print(f"{'Mode':<16} {'R@1':>8} {'R@3':>8} {'R@5':>8} {'MRR':>8}")
    print("-" * 52)
    for mode, m in metrics_by_mode.items():
        print(
            f"{mode:<16} {m['recall_at_1']:>8.4f} {m['recall_at_3']:>8.4f} "
            f"{m['recall_at_5']:>8.4f} {m['mrr']:>8.4f}"
        )

    close_qdrant_clients()
    return payload


if __name__ == "__main__":
    run_evaluation()
