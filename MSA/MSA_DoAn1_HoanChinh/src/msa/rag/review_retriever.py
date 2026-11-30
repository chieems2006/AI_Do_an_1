# repo: src/msa/rag/review_retriever.py
"""Retriever review lúc chạy app: BM25 theo từng SP (bm25_cache) + vector Chroma lọc product_id, ghép RRF.

Cùng công thức với `HybridRetriever` của Chiến (RRF k=60, mỗi nhánh lấy tối đa `pool` ứng viên), nhưng hai nhánh
đọc kho SỐNG (đã đồng bộ theo CRUD) thay vì file chunks.jsonl tĩnh. Luôn lọc theo product_id (QA về 1 SP).
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any


class ReviewHybridRetriever:
    def __init__(self, bm25_cache: Any, store: Any | None, pool: int = 50, rrf_k: int = 60):
        """`store=None` → chỉ BM25 (khi chưa nạp được embedder)."""
        self.bm25, self.store, self.pool, self.rrf_k = bm25_cache, store, pool, rrf_k
        model = getattr(getattr(store, "embedder", None), "key", None) if store else None
        self.name = f"rrf(bm25_per_product+chroma:{model})" if store else "bm25_per_product"

    def search(self, query: str, product_id: str, k: int = 5) -> list[dict]:
        bm = self.bm25.search(query, product_id, k=self.pool)
        if not bm:
            return []
        if self.store is None:
            return [{**c, "bm25_rank": i + 1} for i, c in enumerate(bm[:k])]
        dense = self.store.query(query, product_id=product_id, k=min(self.pool, len(self.bm25.get(product_id).chunks)))
        fused: dict[str, float] = defaultdict(float)
        info: dict[str, dict] = {}
        for rank, c in enumerate(bm):
            fused[c["review_id"]] += 1.0 / (self.rrf_k + rank + 1)
            info[c["review_id"]] = {**c, "bm25_score": c["score"], "bm25_rank": rank + 1}
        for rank, d in enumerate(dense):
            fused[d["review_id"]] += 1.0 / (self.rrf_k + rank + 1)
            if d["review_id"] not in info:  # SP > pool review: ứng viên chỉ có ở nhánh vector
                info[d["review_id"]] = {**d, "field": "review", "chunk_id": f"{product_id}::review::{d['review_id']}"}
            info[d["review_id"]].update(dense_score=d["score"], dense_rank=rank + 1)
        top = sorted(fused, key=lambda r: -fused[r])[:k]
        return [{**info[r], "rrf": round(fused[r], 6)} for r in top]
