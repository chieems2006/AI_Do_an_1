"""Gọi Gemini THẬT (1 lời gọi, tốn quota) – bỏ qua mặc định; chạy: pytest -m live tests/app/test_grounded_live.py"""
from __future__ import annotations

import pytest

from msa import paths

pytestmark = [pytest.mark.live, pytest.mark.realdata]


def test_gemini_grounded_answer_on_real_product(tmp_path):
    paths.load_env_paths()
    key = paths.env_value("GEMINI_API_KEY")
    if not key or not paths.db_path().exists():
        pytest.skip("thiếu GEMINI_API_KEY hoặc dữ liệu thật")
    from msa.llm_gateway import LLMGateway
    from msa.rag.grounded import GroundedQA
    from msa.rag.review_retriever import ReviewHybridRetriever
    from msa.store import db
    from msa.store.review_service import ReviewService
    from msa.store.review_vectors import ReviewVectorStore, get_text_embedder

    svc = ReviewService(paths.db_path(), ReviewVectorStore(get_text_embedder()))
    gw = LLMGateway(model=paths.env_value("GEMINI_MODEL") or "gemini-3.5-flash-lite", api_key=key, max_retries=1,
                    temperature=0.0, cache_path=str(tmp_path / "c.sqlite"), log_path=str(tmp_path / "l.jsonl"))
    qa = GroundedQA(svc.con, ReviewHybridRetriever(svc.bm25, svc.store), llm=gw)
    pid = "shopee_18390665755"
    r = qa.answer("Chất vải áo này có đẹp và đường may có tốt không?", pid, use_cache=False)
    if r["mode"] == "extractive":
        pytest.skip(f"Gemini không dùng được lúc chạy: {r['llm_attempts']}")
    assert r["mode"] == "llm"
    active = {x["review_id"] for x in db.active_reviews(svc.con(), pid)}
    assert r["refused"] or (r["citations"] and all(c["review_id"] in active for c in r["citations"]))
    assert key not in (tmp_path / "l.jsonl").read_text(encoding="utf-8")
