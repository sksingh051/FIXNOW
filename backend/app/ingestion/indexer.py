"""Dense (Qdrant) and sparse (BM25) indexing for manual chunks."""

from __future__ import annotations

import pickle
import re
from pathlib import Path
from typing import Protocol

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams
from rank_bm25 import BM25Okapi

from app.schemas.ingestion import ManualChunk

COLLECTION_NAME = "fixit_chunks"
_QDRANT_CLIENTS: dict[Path, QdrantClient] = {}
_EMBEDDERS: dict[str, SentenceTransformerEmbedder] = {}


class TextEmbedder(Protocol):
    """Protocol for dense text embedding providers."""

    dimension: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of documents into dense vectors."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Embed a single query string into a dense vector."""
        ...


class SentenceTransformerEmbedder:
    """Lazy-loaded sentence-transformers embedder (`BAAI/bge-base-en-v1.5`)."""

    def __init__(self, model_name: str = "BAAI/bge-base-en-v1.5") -> None:
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self._model = SentenceTransformer(model_name)
        dim = self._model.get_sentence_embedding_dimension()
        self.dimension = int(dim) if dim is not None else 768

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Encode document chunks with L2 normalization."""
        if not texts:
            return []
        vectors = self._model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return [vec.tolist() for vec in vectors]

    def embed_query(self, text: str) -> list[float]:
        """Encode a query string using BGE query instruction prefix."""
        query_text = f"Represent this sentence for searching relevant passages: {text}"
        vector = self._model.encode(
            [query_text], normalize_embeddings=True, show_progress_bar=False
        )[0]
        return vector.tolist()


def get_embedder(model_name: str = "BAAI/bge-base-en-v1.5") -> SentenceTransformerEmbedder:
    """Return cached SentenceTransformerEmbedder instance."""
    if model_name not in _EMBEDDERS:
        _EMBEDDERS[model_name] = SentenceTransformerEmbedder(model_name=model_name)
    return _EMBEDDERS[model_name]


def get_qdrant_client(qdrant_path: Path) -> QdrantClient:
    """Return a cached embedded QdrantClient for the given directory path."""
    resolved = qdrant_path.resolve()
    if resolved not in _QDRANT_CLIENTS:
        resolved.mkdir(parents=True, exist_ok=True)
        _QDRANT_CLIENTS[resolved] = QdrantClient(path=str(resolved))
    return _QDRANT_CLIENTS[resolved]


def close_qdrant_clients() -> None:
    """Close cached Qdrant clients (useful for clean test teardown on Windows)."""
    for client in _QDRANT_CLIENTS.values():
        client.close()
    _QDRANT_CLIENTS.clear()


def tokenize_for_bm25(text: str) -> list[str]:
    """Tokenize text while preserving alphanumeric error codes like CH05 or 4E."""
    return re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text.lower())


def ensure_qdrant_collection(client: QdrantClient, vector_size: int) -> None:
    """Create the Qdrant chunks collection if it does not already exist."""
    existing = {col.name for col in client.get_collections().collections}
    if COLLECTION_NAME not in existing:
        client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
        )


def index_chunks_qdrant(
    chunks: list[ManualChunk],
    qdrant_path: Path,
    embedder: TextEmbedder,
) -> None:
    """Embed and upsert manual chunks into embedded Qdrant."""
    if not chunks:
        return

    client = get_qdrant_client(qdrant_path)
    ensure_qdrant_collection(client, vector_size=embedder.dimension)

    texts = [chunk.indexed_text for chunk in chunks]
    vectors = embedder.embed_documents(texts)

    points = [
        PointStruct(
            id=chunk.chunk_id,
            vector=vector,
            payload={
                "chunk_id": chunk.chunk_id,
                "manual_id": chunk.manual_id,
                "brand": chunk.brand,
                "model": chunk.model,
                "series": chunk.series,
                "device_type": chunk.device_type,
                "section_type": chunk.section_type.value,
                "page_no": chunk.page_no,
                "safety_level": chunk.safety_level.value,
                "source_file": chunk.source_file,
                "heading": chunk.heading,
                "text": chunk.text,
                "doc2query": chunk.doc2query,
            },
        )
        for chunk, vector in zip(chunks, vectors, strict=True)
    ]
    client.upsert(collection_name=COLLECTION_NAME, points=points)


def save_bm25_index(chunks: list[ManualChunk], bm25_dir: Path, manual_id: str) -> Path:
    """Build and pickle a BM25 index alongside chunk payloads for a single manual."""
    bm25_dir.mkdir(parents=True, exist_ok=True)
    tokenized_corpus = [tokenize_for_bm25(chunk.indexed_text) for chunk in chunks]
    bm25 = BM25Okapi(tokenized_corpus) if tokenized_corpus else None

    records = [
        {
            "chunk_id": chunk.chunk_id,
            "manual_id": chunk.manual_id,
            "brand": chunk.brand,
            "model": chunk.model,
            "series": chunk.series,
            "device_type": chunk.device_type,
            "section_type": chunk.section_type.value,
            "page_no": chunk.page_no,
            "safety_level": chunk.safety_level.value,
            "source_file": chunk.source_file,
            "heading": chunk.heading,
            "text": chunk.text,
            "doc2query": chunk.doc2query,
        }
        for chunk in chunks
    ]

    output_path = bm25_dir / f"{manual_id}.pkl"
    with output_path.open("wb") as f:
        pickle.dump({"bm25": bm25, "records": records}, f)
    return output_path


def delete_manual_indexes(manual_id: str, qdrant_path: Path, bm25_dir: Path) -> None:
    """Remove Qdrant points and BM25 pickle file for a deleted manual."""
    from qdrant_client.models import FieldCondition, Filter, FilterSelector, MatchValue

    bm25_file = bm25_dir / f"{manual_id}.pkl"
    if bm25_file.exists():
        bm25_file.unlink()

    if qdrant_path.exists():
        client = get_qdrant_client(qdrant_path)
        existing = {col.name for col in client.get_collections().collections}
        if COLLECTION_NAME in existing:
            client.delete(
                collection_name=COLLECTION_NAME,
                points_selector=FilterSelector(
                    filter=Filter(
                        must=[FieldCondition(key="manual_id", match=MatchValue(value=manual_id))]
                    )
                ),
            )
