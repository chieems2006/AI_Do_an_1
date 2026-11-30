"""Giai đoạn 1 – tầng dữ liệu trên dữ liệu tổng hợp (không cần model, không cần dữ liệu thật).

SQLite: ràng buộc schema, transaction rollback, has_reviews. Chroma: upsert/delete/query lọc product_id
với DummyEmbedder, phát hiện lệch SQLite ⇄ Chroma. Hàm suy màu/giới tính ViMRHP, resolve_image.
"""
from __future__ import annotations

import importlib.util
import sqlite3
from pathlib import Path

import pytest

from msa.store import db

ROOT = Path(__file__).resolve().parents[2]


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _product(pid: str, source: str = "vimrhp") -> dict:
    return {"product_id": pid, "source": source, "title": f"SP {pid}", "product_type": "clothing",
            "sub_category": "top", "color": "black", "gender": "Women", "image_path": None, "has_reviews": 0,
            "in_scope": 1}


def _review(rid: str, pid: str, text: str = "vải dày, mặc mát", **kw) -> dict:
    return {"review_id": rid, "product_id": pid, "author_name": "Lan", "rating": 5, "text": text,
            "created_at": "2026-11-30T00:00:00Z", "updated_at": "2026-11-30T00:00:00Z", "source": "user",
            "is_deleted": 0, **kw}


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.sqlite")
    with db.transaction(c):
        db.insert_products(c, [_product("p1"), _product("p2"), _product("f1", "fpi")])
        db.insert_reviews(c, [_review("r1", "p1"), _review("r2", "p1", "đế giày cứng"), _review("r3", "p2")])
        db.refresh_has_reviews(c)
    return c


def test_has_reviews_flag(con):
    flags = dict(con.execute("SELECT product_id, has_reviews FROM products").fetchall())
    assert flags == {"p1": 1, "p2": 1, "f1": 0}


@pytest.mark.parametrize("bad", [{"author_name": "   "}, {"rating": 6}, {"rating": 0}, {"source": "shopee"},
                                 {"text": " "}, {"product_id": "khong_ton_tai"}])
def test_schema_rejects_invalid_review(con, bad):
    with pytest.raises(sqlite3.IntegrityError):
        with db.transaction(con):
            db.insert_reviews(con, [_review("rx", "p1") | bad])
    assert con.execute("SELECT COUNT(*) FROM reviews WHERE review_id='rx'").fetchone()[0] == 0


def test_transaction_rollback_on_external_error(con):
    """Lỗi xảy ra SAU khi ghi SQLite (vd. đồng bộ vector lỗi) → không còn dấu vết trong SQLite."""
    with pytest.raises(RuntimeError):
        with db.transaction(con):
            db.insert_reviews(con, [_review("r9", "p2")])
            con.execute("UPDATE reviews SET is_deleted=1 WHERE review_id='r1'")
            raise RuntimeError("chroma down")
    assert con.execute("SELECT COUNT(*) FROM reviews WHERE review_id='r9'").fetchone()[0] == 0
    assert con.execute("SELECT is_deleted FROM reviews WHERE review_id='r1'").fetchone()[0] == 0


def test_active_reviews_excludes_soft_deleted(con):
    with db.transaction(con):
        con.execute("UPDATE reviews SET is_deleted=1 WHERE review_id='r3'")
        db.refresh_has_reviews(con, "p2")
    assert [r["review_id"] for r in db.active_reviews(con)] == ["r1", "r2"]
    assert db.get_product(con, "p2")["has_reviews"] == 0


def test_chroma_upsert_delete_query_and_consistency(con, tmp_path):
    from msa.rag.retriever import DummyEmbedder
    from msa.store.review_vectors import ReviewVectorStore

    emb = DummyEmbedder()
    emb.key = "dummy"
    store = ReviewVectorStore(emb, path=tmp_path / "chroma")
    store.upsert(db.active_reviews(con))
    assert store.count() == 3
    hits = store.query("đế giày", product_id="p1", k=5)
    assert {h["product_id"] for h in hits} == {"p1"} and hits[0]["review_id"] == "r2"
    assert store.query("vải", product_id="p2", k=5)[0]["review_id"] == "r3"
    # upsert lại cùng id không nhân đôi vector
    store.upsert([_review("r1", "p1", "vải mỏng")])
    assert store.count() == 3 and store.get(["r1"])["documents"] == ["vải mỏng"]

    check = _load_script("check_consistency").check
    assert check(con, store)["ok"]
    with db.transaction(con):
        db.insert_reviews(con, [_review("r4", "p2")])  # có trong SQLite, chưa có vector
    store.delete(["r3"])                                  # vector bị xoá nhưng SQLite vẫn active
    res = check(con, store)
    assert not res["ok"] and set(res["missing_sample"]) == {"r3", "r4"} and res["n_orphan_vectors"] == 0


def test_vimrhp_color_gender_inference():
    bc = _load_script("build_catalog")
    assert bc.vi_color("Áo thun nữ màu đen basic") == "black"
    assert bc.vi_color("Áo sơ mi trắng phối đen") == "multi"
    assert bc.vi_color("Quần jean xanh navy ống rộng") == "blue"
    assert bc.vi_color("Dép cam kết chính hãng") == "unknown"   # 'cam' không bị hiểu nhầm là màu cam
    assert bc.vi_gender("Áo khoác nam nữ unisex", "ThoiTrangNu") == "Unisex"
    assert bc.vi_gender("Giày lười da", "GiayDepNam") == "Men"


def test_resolve_image(monkeypatch, tmp_path):
    from msa import paths

    monkeypatch.setenv("MSA_SHARED_DATA", str(tmp_path / "shared"))
    monkeypatch.setenv("MSA_VIMRHP_IMAGES", str(tmp_path / "vi"))
    assert paths.resolve_image("fpi:fpi_images/1.jpg") == tmp_path / "shared" / "fpi_images" / "1.jpg"
    assert paths.resolve_image("vimrhp:shopee_1.jpg") == tmp_path / "vi" / "shopee_1.jpg"
    assert paths.resolve_image(None) is None


def test_load_env_paths_never_loads_key(tmp_path, monkeypatch):
    from msa import paths

    f = tmp_path / ".env"
    f.write_text("GEMINI_API_KEY=abc\n  MSA_FOO_X=D:/x  \nMSA_BAR_X=<dien vao>\n", encoding="utf-8")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("MSA_FOO_X", raising=False)
    monkeypatch.delenv("MSA_BAR_X", raising=False)
    assert paths.load_env_paths(f) == ["MSA_FOO_X"]
    import os

    assert "GEMINI_API_KEY" not in os.environ and os.environ["MSA_FOO_X"] == "D:/x"


def test_env_value_reads_bracketed_key_without_touching_environ(tmp_path, monkeypatch):
    import os

    from msa import paths

    f = tmp_path / ".env"
    f.write_text("  GEMINI_API_KEY=<abc123XYZ>\nGEMINI_MODEL=<điền tên model>\nX_EMPTY=\n", encoding="utf-8")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    assert paths.env_value("GEMINI_API_KEY", f) == "abc123XYZ"
    assert paths.env_value("GEMINI_MODEL", f) is None and paths.env_value("X_EMPTY", f) is None
    assert "GEMINI_API_KEY" not in os.environ
