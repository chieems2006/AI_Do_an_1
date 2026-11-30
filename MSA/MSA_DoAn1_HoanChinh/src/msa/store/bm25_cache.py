# repo: src/msa/store/bm25_cache.py
"""BM25 theo TỪNG sản phẩm (dùng lại BM25Retriever của Chiến) – dựng lười, dựng lại khi review của SP đổi.

QA luôn lọc theo product_id đang xét nên chỉ cần BM25 trên review của SP đó (≤ ~30 review/SP với ViMRHP):
dựng lại tốn < 1 ms–vài ms, không phải dựng lại toàn kho.
"""
from __future__ import annotations

import threading
from typing import Any, Callable

from msa.rag.ingest import clean_text
from msa.rag.retriever import BM25Retriever


def review_chunk(r: dict) -> dict:
    """Review trong SQLite → chunk theo định dạng kho tri thức của Chiến (field=review)."""
    return {"chunk_id": f"{r['product_id']}::review::{r['review_id']}", "product_id": r["product_id"],
            "field": "review", "text": clean_text(r["text"]), "review_id": r["review_id"], "rating": r["rating"],
            "author_name": r.get("author_name"), "source": r.get("source")}


class ProductBM25Cache:
    def __init__(self, load_reviews: Callable[[str], list[dict]]):
        """`load_reviews(product_id)` → review chưa xoá của SP (đọc từ SQLite)."""
        self.load_reviews = load_reviews
        self._idx: dict[str, BM25Retriever | None] = {}
        self.lock = threading.Lock()
        self.rebuilds = 0

    def rebuild(self, product_id: str) -> BM25Retriever | None:
        chunks = [review_chunk(r) for r in self.load_reviews(product_id)]
        idx = BM25Retriever(chunks) if chunks else None
        with self.lock:
            self._idx[product_id] = idx
            self.rebuilds += 1
        return idx

    def get(self, product_id: str) -> BM25Retriever | None:
        with self.lock:
            if product_id in self._idx:
                return self._idx[product_id]
        return self.rebuild(product_id)

    def search(self, query: str, product_id: str, k: int = 5) -> list[dict]:
        idx = self.get(product_id)
        return idx.search(query, k=k, product_id=product_id) if idx else []

    def invalidate(self, product_id: str | None = None) -> None:
        with self.lock:
            if product_id is None:
                self._idx.clear()
            else:
                self._idx.pop(product_id, None)

    def cached_products(self) -> list[str]:
        return list(self._idx)

    def __contains__(self, product_id: Any) -> bool:
        return product_id in self._idx
