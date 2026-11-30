"""Giai đoạn 1 – kiểm dữ liệu THẬT đã dựng (tự bỏ qua nếu chưa chạy scripts/build_*.py).

Thứ tự dựng: 03_clean.py --out data/build → download_vimrhp_images.py → build_catalog.py →
build_unified_index.py → build_review_vectors.py.
"""
from __future__ import annotations

import json

import pytest

from msa import paths

paths.load_env_paths()
pytestmark = pytest.mark.realdata


def _extra() -> dict:
    """Số SP thêm bởi scripts/import_extra_images.py (0 nếu chưa nhập) – theo loại."""
    rep = paths.results_dir() / "data" / "extra_import.json"
    if not rep.exists():
        return {}
    out: dict = {}
    for k, n in json.loads(rep.read_text(encoding="utf-8"))["added_by_type"].items():
        out[k.split("/")[0]] = out.get(k.split("/")[0], 0) + n
    return out


@pytest.fixture(scope="module")
def con():
    if not paths.db_path().exists():
        pytest.skip("chưa dựng SQLite (scripts/build_catalog.py)")
    from msa.store import db

    return db.connect(paths.db_path())


def test_catalog_counts(con):
    q = lambda s: con.execute(s).fetchall()  # noqa: E731
    ex = _extra()
    # 4.385 FPI từ catalog_clean (+ SP FPI nhập bổ sung bằng import_extra_images.py)
    assert q("SELECT COUNT(*) FROM products WHERE source='fpi' AND image_path NOT LIKE 'extra:%'")[0][0] == 4385
    assert dict(q("SELECT source, COUNT(*) FROM products GROUP BY source")) == {"fpi": 4385 + sum(ex.values()),
                                                                                  "vimrhp": 428}
    assert q("SELECT COUNT(*) FROM reviews WHERE source='vimrhp'")[0][0] == 9317
    # không còn đồng hồ; FPI không có review; mọi SP ViMRHP có review
    assert q("SELECT COUNT(*) FROM products WHERE vimrhp_subcategory='DongHo'")[0][0] == 0
    assert dict(q("SELECT source, SUM(has_reviews) FROM products GROUP BY source")) == {"fpi": 0, "vimrhp": 428}
    base = {"footwear": 1400, "clothing": 2000, "accessory": 700, "headwear": 285}
    assert dict(q("SELECT product_type, COUNT(*) FROM products WHERE source='fpi' GROUP BY 1")) == {
        k: v + ex.get(k, 0) for k, v in base.items()}


def test_review_authors_and_ids(con):
    from msa.store import db

    authors = {r[0] for r in con.execute("SELECT DISTINCT author_name FROM reviews WHERE source='vimrhp'")}
    assert authors == {db.ANON_SHOPEE}
    # review_id = comment_id gốc → khớp evidence_review_ids của eval_qa
    ev = [json.loads(l) for l in (paths.CHIEN / "eval" / "eval_qa.jsonl").open(encoding="utf-8")]
    ids = {i for e in ev for i in (e.get("evidence_review_ids") or [])}
    have = {r[0] for r in con.execute("SELECT review_id FROM reviews")}
    assert ids and ids <= have


def test_images_relative_and_exist(con):
    rows = con.execute("SELECT product_id, image_path FROM products").fetchall()
    assert all(r[1] and r[1].split(":", 1)[0] in ("fpi", "vimrhp", "extra") for r in rows)
    if not (paths.shared_data() / "fpi_images").exists():
        pytest.skip("thiếu MSA_SHARED_DATA/fpi_images")
    missing = [r[0] for r in rows if not paths.resolve_image(r[1]).exists()]
    assert missing == []


def test_unified_index_matches_db(con):
    import numpy as np
    import pandas as pd

    d = paths.unified_index_dir("dinov2_s")
    if not (d / "config.json").exists():
        pytest.skip("chưa dựng index (scripts/build_unified_index.py)")
    cfg = json.loads((d / "config.json").read_text(encoding="utf-8"))
    meta = pd.read_parquet(d / "meta.parquet")
    X = np.load(d / "embeddings.npy")
    from msa.api.searchers import tau_v_from_analysis

    assert cfg["tau_v"] == tau_v_from_analysis("dinov2_s")
    assert len(meta) == len(X) == cfg["n_items"] == 4813 + sum(_extra().values())
    assert set(meta.product_id) == {r[0] for r in con.execute("SELECT product_id FROM products")}
    assert np.allclose(np.linalg.norm(X, axis=1), 1.0, atol=1e-3)


def test_chroma_matches_sqlite(con):
    import importlib.util

    if not paths.chroma_dir().exists():
        pytest.skip("chưa dựng Chroma (scripts/build_review_vectors.py)")
    spec = importlib.util.spec_from_file_location("cc", paths.PROJECT_ROOT / "scripts" / "check_consistency.py")
    cc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cc)
    from msa.store.review_vectors import ReviewVectorStore, default_model_key

    res = cc.check(con, ReviewVectorStore(cc._KeyOnly(default_model_key())))
    assert res["ok"], res
