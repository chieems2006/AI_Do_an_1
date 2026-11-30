# repo: src/msa/store/review_vectors.py
"""Vector review trong ChromaDB persistent – 1 review chưa xoá = 1 vector, `id = review_id`.

- Embedding do code tự tính (không dùng embedding function mặc định của Chroma, tránh tải model ẩn);
  mỗi model một collection riêng `reviews__<model_key>` (đổi model không làm lẫn vector).
- `upsert(reviews)`, `delete(ids)`, `query(text, product_id, k)` lọc theo product_id bằng metadata.
- Embedder cắm được: `get_text_embedder("e5_small" | "dummy" | …)`; giao diện encode_queries/encode_passages
  giống `msa.rag.retriever` để dùng lại STEmbedder/DummyEmbedder của Chiến.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from msa.paths import chroma_dir
from msa.rag.ingest import clean_text

# key ngắn → model HF (thêm model ở đây; Giai đoạn 3 so sánh e5-small với vietnamese-bi-encoder)
TEXT_MODELS = {"e5_small": "intfloat/multilingual-e5-small",
               "bkai_vi": "bkai-foundation-models/vietnamese-bi-encoder",
               "dummy": "dummy-hash-256"}


def default_model_key() -> str:
    return os.environ.get("MSA_REVIEW_EMBEDDER", "e5_small")


def get_text_embedder(key: str | None = None) -> Any:
    """Embedder văn bản theo key; 'dummy' cho test (không tải model)."""
    key = key or default_model_key()
    if key == "dummy":
        from msa.rag.retriever import DummyEmbedder

        emb = DummyEmbedder()
    elif key == "bkai_vi":
        from msa.store.vi_embedder import PyviSTEmbedder

        emb = PyviSTEmbedder(TEXT_MODELS[key])
    else:
        from msa.rag.retriever import STEmbedder

        emb = STEmbedder(TEXT_MODELS.get(key, key))
    emb.key = key
    return emb


def review_doc(r: dict) -> str:
    """Văn bản đem đi mã hoá của một review (NFC, gộp khoảng trắng)."""
    return clean_text(r["text"])


def review_meta(r: dict) -> dict:
    return {"product_id": r["product_id"], "rating": int(r["rating"]), "source": r["source"],
            "author_name": r["author_name"]}


class ReviewVectorStore:
    """Bọc một collection Chroma cho review."""

    def __init__(self, embedder: Any, path: str | Path | None = None, client: Any = None):
        import chromadb
        from chromadb.config import Settings

        self.embedder = embedder
        self.model_key = getattr(embedder, "key", None) or getattr(embedder, "name", "custom")
        self.path = Path(path or chroma_dir())
        self.client = client or chromadb.PersistentClient(path=str(self.path),
                                                          settings=Settings(anonymized_telemetry=False))
        self.name = "reviews__" + "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in self.model_key)
        self.col = self.client.get_or_create_collection(self.name, embedding_function=None,
                                                        metadata={"hnsw:space": "cosine"})

    # ------------------------------------------------------------ ghi
    def upsert(self, reviews: list[dict], batch: int = 256, embeddings: np.ndarray | None = None) -> int:
        """Upsert theo review_id; `embeddings` truyền sẵn (build hàng loạt) hoặc tự mã hoá."""
        n = 0
        for i in range(0, len(reviews), batch):
            part = reviews[i:i + batch]
            docs = [review_doc(r) for r in part]
            E = embeddings[i:i + batch] if embeddings is not None else self.embedder.encode_passages(docs)
            self.col.upsert(ids=[r["review_id"] for r in part], embeddings=np.asarray(E, dtype=np.float32).tolist(),
                            documents=docs, metadatas=[review_meta(r) for r in part])
            n += len(part)
        return n

    def delete(self, ids: Iterable[str]) -> None:
        ids = list(ids)
        if ids:
            self.col.delete(ids=ids)

    def reset(self) -> None:
        """Xoá và tạo lại collection (dùng cho 'Đồng bộ lại toàn bộ')."""
        self.client.delete_collection(self.name)
        self.col = self.client.get_or_create_collection(self.name, embedding_function=None,
                                                        metadata={"hnsw:space": "cosine"})

    # ------------------------------------------------------------ đọc
    def count(self) -> int:
        return self.col.count()

    def all_ids(self) -> set[str]:
        out: set[str] = set()
        n, off, step = self.count(), 0, 5000
        while off < n:
            out.update(self.col.get(limit=step, offset=off, include=[])["ids"])
            off += step
        return out

    def get(self, ids: list[str]) -> dict:
        return self.col.get(ids=ids, include=["documents", "metadatas"])

    def query(self, text: str, product_id: str | None = None, k: int = 5) -> list[dict]:
        """Top-k review gần nhất (cosine) – lọc theo product_id nếu có. score = 1 - distance."""
        q = self.embedder.encode_queries([text])[0]
        where = {"product_id": product_id} if product_id else None
        res = self.col.query(query_embeddings=[np.asarray(q, dtype=np.float32).tolist()], n_results=k, where=where,
                             include=["documents", "metadatas", "distances"])
        out = []
        for rid, doc, meta, dist in zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]):
            out.append({"review_id": rid, "text": doc, **meta, "score": 1.0 - float(dist)})
        return out
