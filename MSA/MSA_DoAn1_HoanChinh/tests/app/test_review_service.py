"""Giai đoạn 2 – CRUD review + đồng bộ SQLite ⇄ Chroma ⇄ BM25 ⇄ cache, kể cả khi đồng bộ lỗi.

Dữ liệu tổng hợp, DummyEmbedder, Chroma trong tmp_path → không cần model/dữ liệu thật.
"""
from __future__ import annotations

import numpy as np
import pytest

from msa.store import db
from msa.store.review_service import ReviewService, ReviewSyncError, ReviewValidationError

ANON = db.ANON_SHOPEE


def _p(pid, n=0):
    return {"product_id": pid, "source": "vimrhp", "title": f"SP {pid}", "product_type": "footwear",
            "sub_category": "sneaker", "color": "white", "gender": "Unisex", "image_path": None, "has_reviews": 0,
            "in_scope": 1}


def _r(rid, pid, text, source="vimrhp"):
    return {"review_id": rid, "product_id": pid, "author_name": ANON if source == "vimrhp" else "Minh",
            "rating": 4, "text": text, "created_at": "2024-01-01T00:00:00Z", "updated_at": "2024-01-01T00:00:00Z",
            "source": source, "is_deleted": 0}


@pytest.fixture()
def svc(tmp_path):
    from msa.llm_gateway import SQLiteCache
    from msa.rag.retriever import DummyEmbedder
    from msa.store.answer_cache import AnswerCache
    from msa.store.review_vectors import ReviewVectorStore

    dbp = tmp_path / "t.sqlite"
    con = db.connect(dbp)
    with db.transaction(con):
        db.insert_products(con, [_p("p1"), _p("p2"), _p("p_empty")])
        db.insert_reviews(con, [_r("r1", "p1", "giày êm chân, đi cả ngày không đau"),
                                _r("r2", "p1", "đế hơi trơn khi trời mưa"),
                                _r("r3", "p2", "màu trắng dễ bẩn")])
        db.refresh_has_reviews(con)
    emb = DummyEmbedder()
    emb.key = "dummy"
    store = ReviewVectorStore(emb, path=tmp_path / "chroma")
    store.upsert(db.active_reviews(con))
    llm_cache = SQLiteCache(tmp_path / "llm.sqlite")
    s = ReviewService(dbp, store, answer_cache=AnswerCache(tmp_path / "ans.sqlite", llm_cache=llm_cache),
                      log_path=tmp_path / "ops.jsonl")
    s.llm_cache = llm_cache
    return s


def _n_active(svc, pid):
    return len(db.active_reviews(svc.con(), pid))


# ------------------------------------------------------------------ luồng chuẩn
def test_add_review_syncs_everything(svc):
    svc.bm25.get("p1")  # BM25 của p1 đã dựng trước
    svc.llm_cache.put("k_p1", "m", {"answer": "cũ"})
    svc.answer_cache.put("p1", "Đế có trơn không?", {"answer": "cũ"}, llm_key="k_p1")
    svc.answer_cache.put("p2", "màu?", {"answer": "giữ"})
    res = svc.add_review("p1", "  Lan  ", 5, "Giày có mùi keo rất nồng lúc mới mở hộp")
    rid = res["review"]["review_id"]
    assert rid.startswith("u_") and res["review"]["author_name"] == "Lan"
    # SQLite + Chroma
    assert svc.get_review(rid)["source"] == "user" and svc.store.get([rid])["ids"] == [rid]
    assert svc.check()["ok"]
    # BM25 của SP đã dựng lại và tìm thấy ngay review mới
    assert svc.bm25.search("mùi keo", "p1", k=1)[0]["review_id"] == rid
    # Chroma lọc đúng SP
    assert any(h["review_id"] == rid for h in svc.store.query("mùi keo nồng", "p1", k=3))
    # cache trả lời + cache LLM của p1 bị xoá, của p2 giữ nguyên
    assert svc.answer_cache.size("p1") == 0 and svc.answer_cache.size("p2") == 1
    assert svc.llm_cache.get("k_p1") is None and res["invalidated"] == {"answers": 1, "llm": 1}
    assert set(res["timing_ms"]) >= {"sqlite_ms", "chroma_ms", "bm25_ms", "cache_ms", "total_ms", "embed_ms"}


def test_first_review_sets_has_reviews(svc):
    assert db.get_product(svc.con(), "p_empty")["has_reviews"] == 0
    rid = svc.add_review("p_empty", "An", 3, "tạm được")["review"]["review_id"]
    assert db.get_product(svc.con(), "p_empty")["has_reviews"] == 1
    svc.delete_review(rid)
    assert db.get_product(svc.con(), "p_empty")["has_reviews"] == 0
    assert svc.bm25.search("tạm được", "p_empty") == []


def test_update_text_and_metadata(svc):
    rid = svc.add_review("p2", "Bình", 2, "dây giày dễ tuột")["review"]["review_id"]
    E_before = np.array(svc.store.col.get(ids=[rid], include=["embeddings"])["embeddings"][0])
    svc.update_review(rid, "Bình", 4, "dây giày dễ tuột")  # chỉ đổi sao → giữ vector, đổi metadata
    g = svc.store.col.get(ids=[rid], include=["embeddings", "metadatas"])
    assert g["metadatas"][0]["rating"] == 4 and np.allclose(g["embeddings"][0], E_before)
    svc.update_review(rid, "Bình T.", 4, "đế cao su bám đường tốt")
    assert svc.store.get([rid])["documents"] == ["đế cao su bám đường tốt"]
    r = svc.get_review(rid)
    assert r["author_name"] == "Bình T." and r["updated_at"] >= r["created_at"]
    assert svc.bm25.search("bám đường", "p2", k=1)[0]["review_id"] == rid


def test_delete_soft_and_removes_vector(svc):
    svc.delete_review("r2")
    r = svc.get_review("r2")
    assert r["is_deleted"] == 1 and svc.store.get(["r2"])["ids"] == []
    assert all(h["review_id"] != "r2" for h in svc.bm25.search("đế trơn mưa", "p1", k=5))
    assert svc.check()["ok"]
    with pytest.raises(ReviewValidationError):
        svc.delete_review("r2")


def test_original_shopee_review_cannot_be_edited(svc):
    with pytest.raises(ReviewValidationError, match="không được sửa"):
        svc.update_review("r1", ANON, 1, "bịa nội dung")
    assert svc.get_review("r1")["text"].startswith("giày êm")


@pytest.mark.parametrize("name,rating,text,msg", [
    ("", 5, "ok", "tên"), ("   ", 5, "ok", "tên"), ("x" * 81, 5, "ok", "Tên"),
    ("A", 6, "ok", "sao"), ("A", 0, "ok", "sao"), ("A", 4.5, "ok", "sao"), ("A", "abc", "ok", "sao"),
    ("A", True, "ok", "sao"), ("A", 5, "  ", "trống"), ("A", 5, "x" * 2001, "tối đa")])
def test_validation(svc, name, rating, text, msg):
    with pytest.raises(ReviewValidationError, match=msg):
        svc.add_review("p1", name, rating, text)
    assert _n_active(svc, "p1") == 2 and svc.check()["ok"]


def test_rating_as_string_digit_ok(svc):
    assert svc.add_review("p1", "A", "3", "ổn")["review"]["rating"] == 3


def test_unknown_product(svc):
    with pytest.raises(ReviewValidationError, match="Không tìm thấy"):
        svc.add_review("khong_co", "A", 5, "x")


# ------------------------------------------------------------------ đồng bộ lỗi → rollback
def test_chroma_upsert_failure_rolls_back_sqlite(svc, monkeypatch):
    def boom(*a, **k):
        raise ConnectionError("chroma down")

    monkeypatch.setattr(svc.store, "upsert", boom)
    with pytest.raises(ReviewSyncError, match="Đã huỷ"):
        svc.add_review("p1", "Lan", 5, "review không được lưu")
    assert _n_active(svc, "p1") == 2
    assert svc.con().execute("SELECT COUNT(*) FROM reviews WHERE text LIKE 'review không%'").fetchone()[0] == 0
    monkeypatch.undo()
    assert svc.check()["ok"]


def test_chroma_delete_failure_keeps_review(svc, monkeypatch):
    monkeypatch.setattr(svc.store, "delete", lambda ids: (_ for _ in ()).throw(TimeoutError("x")))
    with pytest.raises(ReviewSyncError):
        svc.delete_review("r1")
    assert svc.get_review("r1")["is_deleted"] == 0
    monkeypatch.undo()
    assert svc.store.get(["r1"])["ids"] == ["r1"] and svc.check()["ok"]


def test_update_failure_keeps_old_text(svc, monkeypatch):
    rid = svc.add_review("p1", "Lan", 5, "bản gốc")["review"]["review_id"]
    monkeypatch.setattr(svc.store, "upsert", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    with pytest.raises(ReviewSyncError):
        svc.update_review(rid, "Lan", 5, "bản mới")
    assert svc.get_review(rid)["text"] == "bản gốc"
    assert svc.store.get([rid])["documents"] == ["bản gốc"]


@pytest.mark.parametrize("op", ["add", "update", "delete"])
def test_commit_failure_compensates_chroma(svc, op):
    """Chroma đã ghi nhưng COMMIT lỗi → SQLite rollback, Chroma được đưa về trạng thái cũ."""
    rid = svc.add_review("p1", "Lan", 5, "bản gốc")["review"]["review_id"] if op != "add" else None
    svc._pre_commit_hook = lambda: (_ for _ in ()).throw(OSError("disk full"))
    with pytest.raises(ReviewSyncError, match="hoàn tác"):
        if op == "add":
            svc.add_review("p1", "Lan", 5, "không được tồn tại")
        elif op == "update":
            svc.update_review(rid, "Lan", 5, "bản mới")
        else:
            svc.delete_review(rid)
    svc._pre_commit_hook = None
    assert svc.check()["ok"]
    if op == "update":
        assert svc.store.get([rid])["documents"] == ["bản gốc"] and svc.get_review(rid)["text"] == "bản gốc"
    if op == "delete":
        assert svc.get_review(rid)["is_deleted"] == 0 and svc.store.get([rid])["ids"] == [rid]


# ------------------------------------------------------------------ đồng bộ lại
def test_repair_and_resync_all(svc):
    svc.store.delete(["r1"])                                      # thiếu vector
    svc.store.upsert([_r("ghost", "p1", "review ma")])            # vector mồ côi
    bad = svc.check()
    assert not bad["ok"] and bad["n_missing_vectors"] == 1 and bad["n_orphan_vectors"] == 1
    res = svc.repair()
    assert res["ok"] and res["added"] == 1 and res["removed"] == 1
    svc.store.delete(["r3"])
    steps = []
    res = svc.resync_all(progress=lambda f, m: steps.append(f))
    assert res["ok"] and res["n_vectors_chroma"] == 3 and steps[-1] == 1.0
    assert svc.answer_cache.size() == 0


def test_ops_log_written(svc):
    svc.add_review("p1", "Lan", 5, "ok")
    with pytest.raises(ReviewValidationError):
        svc.delete_review("khong_co")
    lines = (svc.log_path).read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and '"op": "add"' in lines[0] and '"ok": true' in lines[0]
