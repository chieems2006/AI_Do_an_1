"""Nhập ảnh bổ sung (scripts/import_extra_images.py): giải đường dẫn `extra:`, hash ảnh, quy tắc trùng của 03_clean."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1].parent


def _mod():
    spec = importlib.util.spec_from_file_location("import_extra", ROOT / "scripts" / "import_extra_images.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_resolve_extra_image_uses_env(tmp_path, monkeypatch):
    from msa import paths

    monkeypatch.setenv("MSA_EXTRA_IMAGES", str(tmp_path))
    assert paths.resolve_image("extra:fpi_1.jpg") == tmp_path / "fpi_1.jpg"


def test_small_hash_robust_to_resolution():
    m = _mod()
    # ảnh có kết cấu (ảnh 1 khối màu làm pHash suy biến) phóng to như ảnh gốc FPI, so với bản 60×80
    rng = np.random.default_rng(0)
    big = Image.fromarray((rng.random((24, 18, 3)) * 255).astype("uint8")).resize((1800, 2400), Image.BILINEAR)
    small = big.resize((60, 80))
    assert (m.small_hash(big) != m.small_hash(small)).sum() <= 8


def test_duplicate_rule_matches_03_clean():
    m = _mod()
    clean = m.load_clean_module()
    ph = np.zeros(64, dtype=bool)
    old = {"product_id": "fpi_1", "product_type": "footwear", "brand": "Nike", "color": "black",
           "title": "Nike Men Black Running Shoes"}
    same = {"product_type": "footwear", "brand": "Nike", "color": "black", "title": "Nike Men Black Running Shoes"}
    assert m.find_duplicate(clean, same, ph, [(old, ph)]) == "fpi_1"
    # pHash gần nhưng khác brand → KHÔNG coi là trùng (pHash ảnh 60×80 va chạm nhiều – 03_clean)
    assert m.find_duplicate(clean, {**same, "brand": "Vans"}, ph, [(old, ph)]) is None
    near = ph.copy()
    near[0] = True
    assert m.find_duplicate(clean, same, near, [(old, ph)]) is None


def test_imported_rows_in_db_if_built():
    from msa.paths import db_path, load_env_paths, results_dir, resolve_image

    load_env_paths()
    rep = results_dir() / "data" / "extra_import.json"
    if not db_path().exists() or not rep.exists():
        pytest.skip("chưa nhập ảnh bổ sung")
    from msa.store import db

    con = db.connect(db_path())
    rows = con.execute("SELECT product_id, image_path, product_type FROM products WHERE image_path LIKE 'extra:%'").fetchall()
    assert len(rows) == json.loads(rep.read_text(encoding="utf-8"))["status"]["add"]
    assert all(resolve_image(r[1]).exists() for r in rows[:20])
    assert {r[2] for r in rows} <= {"clothing", "footwear", "headwear"}
