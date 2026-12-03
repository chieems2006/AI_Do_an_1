"""Giai đoạn 4 – IntentRouter nhiều tầng + ShopAgent (ảnh / ảnh+câu hỏi / text, bộ nhớ phiên, nhãn nguồn, log).

Dữ liệu tổng hợp, DummyEmbedder, visual searcher giả (điểm cố định), LLM giả – không gọi Gemini.
"""
from __future__ import annotations

import io
import json

import pytest
from PIL import Image

from msa.agent.intent_clf import IntentRouter, LRIntentClassifier
from msa.rag.grounded import CircuitBreaker
from msa.store import db


def jpeg(color=(200, 30, 30)) -> bytes:
    """Ảnh có nội dung (vật thể trên nền trắng) – ảnh một màu bị validate_image chặn đúng như thiết kế."""
    from PIL import ImageDraw

    im = Image.new("RGB", (96, 120), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.ellipse((10, 30, 86, 100), fill=color)
    d.rectangle((30, 10, 66, 40), fill=(20, 20, 20))
    b = io.BytesIO()
    im.save(b, "JPEG")
    return b.getvalue()


class StubLLM:
    model = "stub"

    def __init__(self, answer='{"route": "gemini_ood", "confidence": 0.9}', error=None):
        self.answer, self.error, self.calls = answer, error, 0

    def generate(self, prompt, system=None, **kw):
        self.calls += 1
        if self.error:
            return {"answer": "", "error": self.error, "source": "fallback"}
        return {"answer": self.answer, "error": None, "source": "gemini", "cached": False}


# ------------------------------------------------------------------ IntentRouter
@pytest.fixture(scope="module")
def clf():
    return LRIntentClassifier()


def test_router_stages_and_llm_only_when_unsure(clf):
    llm = StubLLM()
    r = IntentRouter(clf=clf, llm=llm)
    assert r.route("", b"img")["route"] == "visual"
    assert r.route("so sánh 2 đôi giày này", None, {"last_results": ["a", "b"]})["stage"] == "rule"
    assert r.route("tim giay sneaker trang cho nam")["route"] == "search"   # không dấu
    assert r.route("sp nay co ben ko", None, {"current_product_id": "p"})["route"] == "qa"  # teencode
    assert llm.calls == 0  # câu rõ ràng không gọi LLM
    out = r.route("ừm thế thì sao nhỉ")
    assert out["stage"] == "llm" and out["llm_called"] and llm.calls == 1


def test_router_llm_error_opens_breaker_and_falls_back(clf):
    br = CircuitBreaker()
    llm = StubLLM(error="HTTP 429: x PerDay")
    r = IntentRouter(clf=clf, llm=llm, breaker=br)
    out = r.route("ừm thế thì sao nhỉ")
    assert out["stage"] == "rule_fallback" and br.is_open() and out["llm_called"]
    out = r.route("ừm thế thì sao nhỉ")
    assert llm.calls == 1 and not out["llm_called"]  # mạch mở → không gọi lại


def test_clarify_at_most_once(clf):
    r = IntentRouter(clf=clf)
    assert r.route("cái đó")["route"] == "clarify"
    second = r.route("cái đó", None, {"clarify_count": 1})
    assert second["route"] != "clarify"


# ------------------------------------------------------------------ ShopAgent
class FakeVisual:
    tau_v = 0.59

    def __init__(self):
        self.hits = []

    def search(self, image, k=10, product_type=None):
        return self.hits[:k]


@pytest.fixture()
def agent(tmp_path, clf):
    from msa.agent.shop_agent import ShopAgent, catalog_frame
    from msa.api.product_query import PreciseSearcher
    from msa.rag.grounded import GroundedQA
    from msa.rag.retriever import DummyEmbedder
    from msa.rag.review_retriever import ReviewHybridRetriever
    from msa.store.review_service import ReviewService
    from msa.store.review_vectors import ReviewVectorStore

    dbp = tmp_path / "t.sqlite"
    con = db.connect(dbp)
    P = lambda pid, t, pt="footwear", sub="sneaker", c="white", src="vimrhp": {  # noqa: E731
        "product_id": pid, "source": src, "title": t, "product_type": pt, "sub_category": sub, "color": c,
        "gender": "Men", "image_path": None, "has_reviews": 0, "in_scope": 1}
    with db.transaction(con):
        db.insert_products(con, [P("s1", "Giày sneaker trắng nam A"), P("s2", "Giày sneaker trắng nam B"),
                                 P("s3", "Giày sneaker đen nam C", c="black"), P("a1", "Áo thun nam", "clothing", "top"),
                                 P("f1", "Nike Men White Sneaker", src="fpi")])
        db.insert_reviews(con, [{"review_id": f"r{i}", "product_id": pid, "author_name": db.ANON_SHOPEE, "rating": 5,
                                 "text": t, "created_at": "2024", "updated_at": "2024", "source": "vimrhp"}
                                for i, (pid, t) in enumerate([("s1", "Đế êm, đi cả ngày không đau chân"),
                                                              ("s2", "Đế cứng, đi lâu hơi đau"),
                                                              ("s2", "Giao hàng nhanh")])])
        db.refresh_has_reviews(con)
    emb = DummyEmbedder(); emb.key = "dummy"  # noqa: E702
    store = ReviewVectorStore(emb, path=tmp_path / "chroma")
    store.upsert(db.active_reviews(con))
    svc = ReviewService(dbp, store)
    br = CircuitBreaker()
    qa = GroundedQA(svc.con, ReviewHybridRetriever(svc.bm25, store), llm=None, breaker=br)
    cat = catalog_frame(svc.con())
    vis = FakeVisual()
    chat = StubLLM(answer="Chào bạn! Mình có thể giúp bạn tìm giày, áo, mũ, phụ kiện.")
    a = ShopAgent(IntentRouter(clf=clf), svc.con, visual=vis, gate={"tau_v": 0.59, "delta": 0.08}, qa=qa,
                  searcher=PreciseSearcher(cat), catalog=cat, llm=chat, breaker=br, log_path=tmp_path / "requests.jsonl")
    a.vis, a.svc, a.chat = vis, svc, chat
    return a


def test_image_only_returns_top5_with_scores(agent):
    agent.vis.hits = [{"product_id": p, "score": s} for p, s in
                      [("s1", 0.9), ("s2", 0.85), ("s3", 0.7), ("f1", 0.65), ("a1", 0.6), ("x", 0.5)]]
    S = {}
    r = agent.handle(None, jpeg(), S)
    assert r["route"] == "visual" and r["label"] == "store" and len(r["items"]) == 5
    assert r["items"][0]["score"] == 0.9 and S["last_results"][:2] == ["s1", "s2"]


def test_image_below_tau_v_no_match(agent):
    agent.vis.hits = [{"product_id": "s1", "score": 0.4}, {"product_id": "s2", "score": 0.3}]
    r = agent.handle(None, jpeg(), {})
    assert r["label"] == "system" and r["items"] == [] and "chưa thấy" in r["answer"]


def test_image_plus_question_binds_when_gap_large(agent):
    agent.vis.hits = [{"product_id": "s1", "score": 0.95}, {"product_id": "s2", "score": 0.80}]
    S = {}
    r = agent.handle("đôi này đi có êm chân không?", jpeg(), S)
    assert r["route"] == "visual+qa" and r["gate"]["bound"] and S["current_product_id"] == "s1"
    assert r["citations"] and r["citations"][0]["review_id"] == "r0" and r["label"] == "store"


def test_image_plus_question_unsure_asks_then_answers_choice(agent):
    agent.vis.hits = [{"product_id": "s1", "score": 0.90}, {"product_id": "s2", "score": 0.88},
                      {"product_id": "s3", "score": 0.80}]
    S = {}
    r = agent.handle("đế giày có êm không?", jpeg(), S)
    assert r["needs_choice"] and len(r["items"]) == 3 and S["pending_question"] and r["label"] == "system"
    r2 = agent.handle("cái thứ 2", None, S)
    assert r2["route"] == "visual+qa" and r2["product_id"] == "s2" and "pending_question" not in S
    assert r2["citations"] and r2["citations"][0]["product_id"] == "s2"


def test_image_plus_non_question_is_visual_search(agent):
    agent.vis.hits = [{"product_id": "s1", "score": 0.95}, {"product_id": "s2", "score": 0.80}]
    r = agent.handle("tìm mẫu giống thế này", jpeg(), {})
    assert r["route"] == "visual" and len(r["items"]) == 2


def test_invalid_image_rejected(agent):
    r = agent.handle(None, b"khong phai anh", {})
    assert r["label"] == "system" and r.get("error")
    blank = io.BytesIO()
    Image.new("RGB", (64, 80), (200, 30, 30)).save(blank, "JPEG")
    assert agent.handle(None, blank.getvalue(), {})["error"] == "blank_image"


def test_text_search_then_ordinal_qa_and_compare(agent):
    S = {}
    r = agent.handle("tìm giày sneaker trắng cho nam", None, S)
    assert r["route"] == "search" and r["label"] == "store" and len(S["last_results"]) >= 2
    ids = list(S["last_results"])
    r = agent.handle("đôi thứ 2 đi có êm không", None, S)
    assert r["route"] == "qa" and r["product_id"] == ids[1]
    r = agent.handle("so sánh cái thứ 1 và cái thứ 2", None, S)
    assert r["route"] == "compare" and r["table"]["columns"] == ids[:2] and r["label"] == "store"


def test_compare_uses_live_review_counts_and_rejects_mixed_types(agent):
    S = {"last_results": ["s1", "s3"]}
    agent.svc.add_review("s3", "Lan", 4, "đẹp")
    r = agent.handle("so sánh 2 đôi này", None, S)
    rc = next(x for x in r["table"]["rows"] if x["key"] == "rating_count")["values"]
    assert rc["s3"] == 1 and rc["s1"] == 1
    r = agent.handle("so sánh 2 cái vừa tìm", None, {"last_results": ["s1", "a1"]})
    assert r["label"] == "system" and "cùng nhóm" in r["answer"]


def test_qa_without_product_asks(agent):
    r = agent.handle("chất liệu có tốt không?", None, {})
    assert r["route"] in ("qa", "clarify") and r["label"] == "system"


def test_chitchat_gemini_label_and_store_fact_guard(agent):
    r = agent.handle("chào shop", None, {})
    assert r["route"] == "gemini_chitchat" and r["label"] == "gemini" and r["label_vi"] == "Trả lời bởi Gemini"
    agent.chat.answer = "Shop đang giảm giá 50% cho giày Nike, giá chỉ 200k!"
    r = agent.handle("hello shop", None, {})
    assert r["store_fact_flags"] and "200k" not in r["answer"]


def test_gemini_error_is_system_message_and_opens_breaker(agent):
    agent.chat.error = "HTTP 429 PerDay"
    r = agent.handle("chào shop", None, {})
    assert r["label"] == "system" and r["source"] == "fallback" and agent.breaker.is_open()


def test_request_log_has_route_and_no_image_bytes(agent):
    agent.vis.hits = [{"product_id": "s1", "score": 0.95}, {"product_id": "s2", "score": 0.80}]
    agent.handle(None, jpeg(), {}, session_id="abc")
    agent.handle("tìm giày sneaker", None, {}, session_id="abc")
    recs = [json.loads(l) for l in agent.log_path.read_text(encoding="utf-8").splitlines()]
    assert [r["route"] for r in recs] == ["visual", "search"]
    assert all(set(r) >= {"request_id", "route", "source", "label", "latency_ms", "timings"} for r in recs)
    assert recs[0]["has_image"] and recs[0]["image_sha"] and recs[0]["session"] != "abc"
    assert "ÿØ" not in agent.log_path.read_text(encoding="utf-8")  # không có byte JPEG trong log


def test_rule_fix_co_tot_and_tat_ca_not_out_of_scope():
    """Lỗi cũ: 'o to' (ô tô) khớp 'c[o to]t' và 'tat' (tất/vớ) khớp 'tất cả' → câu hỏi SP bị đẩy sang gemini_ood."""
    from msa.agent.router import Router

    r = Router()
    assert r.route("chất liệu áo này có tốt không?", None, {"current_product_id": "p"})["route"] == "qa"
    assert r.route("đôi này có tốt hơn đôi kia không", None, {"last_results": ["a", "b"]})["route"] != "gemini_ood"
    assert r.route("cho mình xem tất cả giày sneaker")["route"] == "search"
    assert r.route("mua ô tô cũ ở đâu")["route"] == "gemini_ood"  # ô tô thật vẫn ngoài phạm vi
