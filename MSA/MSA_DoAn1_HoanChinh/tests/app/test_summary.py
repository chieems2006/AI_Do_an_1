"""Tóm tắt khách quan (GroundedQA.summarize): thống kê bằng code, guard ý không nguồn, cache xoá khi CRUD, dự phòng."""
from __future__ import annotations

import json

import pytest

from msa.rag.grounded import balanced_reviews, guard_summary, review_stats
from msa.store import db

from test_grounded_qa import qa  # noqa: F401 – dùng lại fixture dữ liệu tổng hợp


class SummaryMock:
    model = "mock-summary"

    def __init__(self, error=None):
        self.calls, self.error, self.last_kw = 0, error, None

    def generate(self, prompt, system=None, **kw):
        self.calls += 1
        self.last_kw = kw
        if self.error:
            return {"answer": "", "source": "fallback", "error": self.error}
        obj = {"uu_diem": [{"y": "Đế êm, đi lâu không đau [r1]", "ids": ["r1"]},
                           {"y": "Bền suốt 5 năm", "ids": ["r99"]}],          # mã bịa → bị bỏ
               "nhuoc_diem": [{"y": "Màu trắng dễ bẩn", "ids": ["r3", "r4"]}],  # r4 thuộc SP khác → bỏ mã đó
               "trai_chieu": [], "tom_tat": "80% khách hài lòng"}              # có con số → bỏ câu
        return {"answer": json.dumps(obj, ensure_ascii=False), "source": "gemini", "error": None}

    def cache_key(self, prompt, system, kw):
        return "s" + str(hash(prompt))


def test_stats_are_computed_by_code(qa):  # noqa: F811
    s = review_stats(qa.get_con(), "p1")
    assert s["n"] == 3 and s["dist"][5] == 2 and s["dist"][3] == 1 and s["avg"] == pytest.approx(4.33, abs=0.01)


def test_balanced_selection_keeps_minority_ratings(tmp_path):
    con = db.connect(tmp_path / "b.sqlite")
    with db.transaction(con):
        db.insert_products(con, [{"product_id": "p", "source": "vimrhp", "title": "x", "product_type": "footwear",
                                      "has_reviews": 0, "in_scope": 1}])
        db.insert_reviews(con, [{"review_id": f"r{i}", "product_id": "p", "author_name": "a", "rating": 5 if i < 40 else 1,
                                 "text": "t" * (i + 1), "created_at": f"2024-{i:03d}", "updated_at": "x",
                                 "source": "user"} for i in range(42)])
    picked = balanced_reviews(con, "p", limit=10)
    assert len(picked) == 10 and sum(r["rating"] == 1 for r in picked) == 2  # 2 review 1★ không bị lấn át


def test_guard_summary_drops_unsupported_points_and_numbers():
    out, meta = guard_summary({"uu_diem": [{"y": "A [x]", "ids": ["x"]}, {"y": "B", "ids": []}],
                               "tom_tat": "Có 3 review khen"}, {"x"})
    assert out["uu_diem"] == [{"y": "A", "ids": ["x"]}] and out["tom_tat"] == "" and meta["dropped"] == ["B"]


def test_summarize_llm_guarded_cached_and_invalidated(qa):  # noqa: F811
    m = SummaryMock()
    qa.llm = m
    r = qa.summarize("p1")
    assert r["mode"] == "llm" and r["route"] == "summary" and m.last_kw.get("json_mode")
    s = r["summary"]
    assert [it["ids"] for it in s["uu_diem"]] == [["r1"]] and s["nhuoc_diem"][0]["ids"] == ["r3"]
    assert s["tom_tat"] == "" and "5 năm" not in r["answer"] and "(1 review)" in r["answer"]
    assert {c["review_id"] for c in r["citations"]} == {"r1", "r3"} and r["stats"]["n"] == 3
    assert qa.summarize("p1").get("cached") and m.calls == 1
    qa.svc.add_review("p1", "Lan", 1, "Đế bong keo sau 1 tuần")      # CRUD → cache tóm tắt bị xoá
    r2 = qa.summarize("p1")
    assert not r2.get("cached") and m.calls == 2 and r2["stats"]["n"] == 4


def test_summarize_falls_back_to_extractive_and_handles_no_reviews(qa):  # noqa: F811
    qa.llm = SummaryMock(error="HTTP 429 PerDay")
    r = qa.summarize("p2")
    assert r["mode"] == "extractive" and r["summary"]["nhuoc_diem"][0]["ids"] == ["r4"] and qa.breaker.is_open()
    assert qa.summarize("p0")["mode"] == "no_reviews"
