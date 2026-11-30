"""Giai đoạn 3 – RAG grounded: guard sau sinh, trích dẫn, ngắt mạch, chế độ trích xuất, đồng bộ với CRUD.

Dữ liệu tổng hợp + DummyEmbedder + MockLLM (không gọi Gemini). Test cuối chạy trên bản sao dữ liệu thật (realdata).
"""
from __future__ import annotations

import re

import pytest

from msa.rag.grounded import (CircuitBreaker, GroundedQA, NO_INFO_PREFIX, NO_REVIEW_MSG, format_citation, guard,
                              render, split_sentences)
from msa.rag.retriever import tokenize
from msa.store import db


# ------------------------------------------------------------------ guard
def test_guard_keeps_only_valid_citations():
    ans = ("Theo review của khách, vải dày [r1]. Giá hiện tại 199k. Đế bám tốt [r2, r9]. "
           "Màu đẹp [C1]. Giao nhanh [zz]. Đóng gói kỹ.\n[r3]")
    g = guard(ans, {"r1", "r2", "r3"})
    assert [ids for _, ids in g["sentences"]] == [["r1"], ["r2"], ["r3"]]
    assert g["sentences"][2][0].startswith("Đóng gói kỹ")  # dòng chỉ có mã → thuộc câu ngay trước
    assert "Giá hiện tại 199k." in g["dropped"] and "Màu đẹp [C1]." in g["dropped"]
    assert any("Giao nhanh" in d for d in g["dropped"])  # mã lạ (review SP khác / bịa) → bỏ câu


def test_citation_only_fragment_attaches_to_previous_sentence():
    assert split_sentences("Vải dày. [r1] Mặc ấm.") == ["Vải dày. [r1]", "Mặc ấm."]
    assert split_sentences("Vải dày. [r1][r2]. Mặc ấm [r3].") == ["Vải dày. [r1][r2].", "Mặc ấm [r3]."]


def test_no_info_sentence_kept_without_citation_and_render_numbers():
    g = guard("Vải mát [r2][r1]. Hiện chưa có review nào nói về độ co giãn.", {"r1", "r2"})
    assert g["no_info"] and g["n_cited"] == 1
    assert render(g["sentences"], g["no_info"], ["r2", "r1"]) == "Vải mát [1][2]. Hiện chưa có review nào nói về độ co giãn."


def test_circuit_breaker_cooldowns():
    now = [1000.0]
    b = CircuitBreaker(clock=lambda: now[0])
    b.record_failure("HTTP 429: quota | quotaId=GenerateRequestsPerDayPerProjectPerModel")
    assert b.is_open() and b.status()["seconds_left"] == 3600
    now[0] += 3601
    assert not b.is_open()
    b.record_failure("HTTP 429: per minute")
    assert b.status()["seconds_left"] == 60
    b.record_success()
    assert not b.is_open()


# ------------------------------------------------------------------ pipeline (tổng hợp)
class GroundedMock:
    """LLM giả 'ngoan': trích các review có chung từ khoá với câu hỏi + thêm 1 câu bịa không trích dẫn."""

    model = "mock-grounded"

    def __init__(self, error: str | None = None):
        self.calls, self.error = 0, error

    def generate(self, prompt, system=None, **kw):
        self.calls += 1
        if self.error:
            return {"answer": "bận", "source": "fallback", "error": self.error, "cached": False}
        q = prompt.split("CÂU HỎI:")[-1]
        from msa.rag.grounded import STOP

        qt = {t for t in tokenize(q) if len(t) > 2 and t not in STOP}
        hits = [(rid, txt) for rid, txt in re.findall(r"^\[([^\]]+)\] \(\d★\) (.*)$", prompt, re.M)
                if qt & set(tokenize(txt))]
        if not hits:
            return {"answer": "Hiện chưa có review nào nói về điều này.", "source": "gemini", "error": None}
        body = " ".join(f"Theo review của khách, {t[:40]} [{r}]." for r, t in hits[:2])
        return {"answer": body + " Shop đang giảm giá 50% hôm nay.", "source": "gemini", "error": None, "cached": False}

    def cache_key(self, prompt, system, kw):
        return "k" + str(hash(prompt))


@pytest.fixture()
def qa(tmp_path):
    from msa.llm_gateway import SQLiteCache
    from msa.rag.retriever import DummyEmbedder
    from msa.rag.review_retriever import ReviewHybridRetriever
    from msa.store.answer_cache import AnswerCache
    from msa.store.review_service import ReviewService
    from msa.store.review_vectors import ReviewVectorStore

    dbp = tmp_path / "t.sqlite"
    con = db.connect(dbp)
    P = lambda pid: {"product_id": pid, "source": "vimrhp", "title": f"Giày {pid}", "product_type": "footwear",  # noqa: E731
                     "sub_category": "sneaker", "color": "white", "gender": "Unisex", "image_path": None,
                     "has_reviews": 0, "in_scope": 1}
    R = lambda rid, pid, t, s=5: {"review_id": rid, "product_id": pid, "author_name": db.ANON_SHOPEE,  # noqa: E731
                                  "rating": s, "text": t, "created_at": "2024", "updated_at": "2024", "source": "vimrhp"}
    with db.transaction(con):
        db.insert_products(con, [P("p1"), P("p2"), P("p0")])
        db.insert_reviews(con, [R("r1", "p1", "Đế giày êm, đi cả ngày không đau chân."),
                                R("r2", "p1", "Giao hàng nhanh, đóng gói kỹ."),
                                R("r3", "p1", "Màu trắng hơi dễ bẩn.", 3),
                                R("r4", "p2", "Đế cứng, đi đau chân.", 2)])
        db.refresh_has_reviews(con)
    emb = DummyEmbedder(); emb.key = "dummy"  # noqa: E702
    store = ReviewVectorStore(emb, path=tmp_path / "chroma")
    store.upsert(db.active_reviews(con))
    llm_cache = SQLiteCache(tmp_path / "llm.sqlite")
    cache = AnswerCache(tmp_path / "ans.sqlite", llm_cache=llm_cache)
    svc = ReviewService(dbp, store, answer_cache=cache)
    llm = GroundedMock()
    q = GroundedQA(svc.con, ReviewHybridRetriever(svc.bm25, store), llm=llm, answer_cache=cache)
    q.svc, q.mock = svc, llm
    return q


def test_answer_cites_and_guard_drops_hallucination(qa):
    r = qa.answer("Đế giày có êm chân không?", "p1")
    assert r["mode"] == "llm" and not r["refused"] and r["source"] == "internal" and r["label"] == "store"
    assert "r1" in [c["review_id"] for c in r["citations"]]
    assert "giảm giá" not in r["answer"] and r["guard"]["dropped"] == 1
    assert all(c["product_id"] == "p1" for c in r["citations"]) and "r4" not in r["contexts"]
    c = r["citations"][0]
    assert format_citation(c).startswith(f"{db.ANON_SHOPEE} – {c['review_id']} – ")
    assert "[1]" in r["answer"] and "[r1]" not in r["answer"]


def test_answer_cache_hit_then_invalidated_by_crud(qa):
    qa.answer("Đế giày có êm chân không?", "p1")
    r2 = qa.answer("de giay co em chan ko", "p1")  # cùng câu hỏi sau chuẩn hoá (không dấu, teencode)
    assert r2.get("cached") and qa.mock.calls == 1
    qa.svc.add_review("p1", "Lan", 1, "Đế giày bị bong keo sau 1 tuần")
    r3 = qa.answer("Đế giày có êm chân không?", "p1")
    assert not r3.get("cached") and qa.mock.calls == 2


def test_new_review_cited_immediately_then_gone_after_delete(qa):
    """Kiểm thử runtime: thêm review đặc biệt → hỏi ngay → trích review mới; xoá → hỏi lại → không còn trích."""
    rid = qa.svc.add_review("p1", "Tuấn", 4, "Lót giày có mùi hương bạc hà rất dễ chịu")["review"]["review_id"]
    r = qa.answer("Lót giày có mùi bạc hà không?", "p1")
    assert rid in [c["review_id"] for c in r["citations"]]
    assert any(c["author_name"] == "Tuấn" for c in r["citations"])
    qa.svc.delete_review(rid)
    r = qa.answer("Lót giày có mùi bạc hà không?", "p1")
    assert rid not in [c["review_id"] for c in r["citations"]] and rid not in r["contexts"]


def test_refusal_when_no_relevant_review(qa):
    r = qa.answer("Có bảo hành không?", "p1")
    assert r["refused"] and r["answer"].startswith(NO_INFO_PREFIX) and r["citations"] == []


def test_llm_citing_other_product_is_refused(qa):
    class Liar(GroundedMock):
        def generate(self, prompt, system=None, **kw):
            return {"answer": "Đế cứng, đi đau chân [r4].", "source": "gemini", "error": None}

    qa.llm = Liar()
    r = qa.answer("Đế có cứng không?", "p1")
    assert r["refused"] and r["guard"]["kept"] == 0 and r["citations"] == []


def test_product_without_reviews_no_llm_call(qa):
    r = qa.answer("Có êm không?", "p0")
    assert r["mode"] == "no_reviews" and r["answer"] == NO_REVIEW_MSG and r["label"] == "system"
    assert qa.mock.calls == 0
    assert qa.answer("x", "khong_ton_tai")["mode"] == "error"


def test_429_opens_breaker_and_falls_back_to_extractive(qa):
    qa.llm = GroundedMock(error="HTTP 429: quota | quotaId=GenerateRequestsPerDayPerProjectPerModel")
    r = qa.answer("Giao hàng có nhanh không?", "p1")
    assert r["mode"] == "extractive" and qa.breaker.is_open() and qa.llm.calls == 1
    assert r["citations"][0]["review_id"] == "r2" and "Giao hàng nhanh" in r["citations"][0]["excerpt"]
    assert 2 <= len(r["citations"]) <= 3 and r["answer"].startswith("Trợ lý AI tạm thời")
    r = qa.answer("Màu có dễ bẩn không?", "p1")  # mạch mở → không gọi LLM nữa
    assert qa.llm.calls == 1 and r["mode"] == "extractive" and r["llm_attempts"][0]["skipped"] == "circuit_open"


def test_local_llm_used_when_breaker_open(qa):
    qa.breaker.record_failure("HTTP 429 PerDay")
    local = GroundedMock()
    local.model = "ollama:qwen"
    qa.local_llm = local
    r = qa.answer("Đế giày có êm chân không?", "p1")
    assert r["mode"] == "llm" and r["llm"]["llm"] == "ollama:qwen" and qa.mock.calls == 0


def test_extractive_refuses_without_keyword_match(qa):
    r = qa.answer("Có bảo hành không?", "p1", force_mode="extractive")
    assert r["refused"] and r["mode"] == "extractive"


# ------------------------------------------------------------------ dữ liệu thật (bản sao, e5 thật, không LLM)
@pytest.mark.realdata
def test_runtime_add_ask_delete_on_real_data(tmp_path):
    import shutil

    from msa import paths
    from msa.rag.review_retriever import ReviewHybridRetriever
    from msa.store.review_service import ReviewService
    from msa.store.review_vectors import ReviewVectorStore, get_text_embedder

    paths.load_env_paths()
    if not paths.db_path().exists() or not paths.chroma_dir().exists():
        pytest.skip("chưa dựng dữ liệu thật")
    shutil.copy2(paths.db_path(), tmp_path / "msa.sqlite")
    shutil.copytree(paths.chroma_dir(), tmp_path / "chroma")
    svc = ReviewService(tmp_path / "msa.sqlite", ReviewVectorStore(get_text_embedder("e5_small"), path=tmp_path / "chroma"))
    qa = GroundedQA(svc.con, ReviewHybridRetriever(svc.bm25, svc.store), llm=None)
    pid = "shopee_18390665755"
    q = "Áo có mùi hương bạc hà không?"
    before = qa.answer(q, pid)
    rid = svc.add_review(pid, "Kiểm thử", 4, "Áo giặt xong vẫn còn mùi hương bạc hà thơm mát rất lạ")["review"]["review_id"]
    r = qa.answer(q, pid)
    assert r["citations"][0]["review_id"] == rid and "bạc hà" in r["citations"][0]["excerpt"]
    svc.delete_review(rid)
    r = qa.answer(q, pid)
    assert rid not in [c["review_id"] for c in r["citations"]] and rid not in r["contexts"]
    assert r["contexts"] == before["contexts"]


def test_excerpt_window_centres_on_matching_words():
    from msa.rag.grounded import best_snippet

    long = ("Chất liệu cao su màu be giao hàng nhanh đóng gói cẩn thận shop tư vấn nhiệt tình " * 3
            + "nhưng mọi người nên lùi size vì form to lắm nha")
    ex, sc = best_snippet(long, "có nên lùi size không", max_chars=80)
    assert "lùi size" in ex and len(ex) <= 82 and ex.startswith("…") and sc > 0


def test_extractive_keeps_de_sole_keyword():
    """'đế' (đế giày) bỏ dấu thành 'de' – không được coi là hư từ 'để'."""
    from msa.rag.grounded import extractive_answer

    picked, matched = extractive_answer("đế giày có êm không?", [{"review_id": "x", "text": "Đế cứng, đi lâu hơi đau"}])
    assert matched and picked[0]["score"] > 0


def test_guard_drops_clause_with_only_invalid_citation():
    """Lỗi thật (qa074, chế độ lô): vế thứ 2 trích mã của câu hỏi KHÁC → phải bỏ cả vế, không chỉ bỏ mã."""
    ans = "Theo review của khách, quai vải nhung và đế cao su [12425315585], hoặc vải và cao su [99999]."
    g = guard(ans, {"12425315585"})
    text = g["sentences"][0][0]
    assert text == "Theo review của khách, quai vải nhung và đế cao su [12425315585]."
    assert g["dropped"] == ["hoặc vải và cao su"]
    g = guard("Vải dày [a], mặc ấm [b][x].", {"a", "b"})
    assert g["sentences"][0][0] == "Vải dày [a], mặc ấm [b]." and g["dropped"] == []  # vế có [b] hợp lệ → giữ, chỉ bỏ [x]
