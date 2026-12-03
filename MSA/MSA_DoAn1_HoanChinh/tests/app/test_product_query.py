"""Tìm chính xác (msa.api.product_query): phân tích câu hỏi, loại SP theo tiêu đề, lọc cứng + gợi ý cùng loại."""
from __future__ import annotations

import pandas as pd
import pytest

from msa.api.product_query import PreciseSearcher, describe, parse_query, product_kinds, title_colors


@pytest.mark.parametrize("q, kinds, colors, genders", [
    ("áo khoác màu xanh lá cây", {"jacket"}, {"green"}, None),
    ("quần jean nam", {"jeans"}, set(), {"Men", "Unisex"}),
    ("quần bò nữ màu đen", {"jeans"}, {"black"}, {"Women", "Unisex"}),   # "bò" ở đây là quần bò, không phải màu
    ("váy đỏ", {"dress"}, {"red"}, None),
    ("chân váy trắng", {"skirt"}, {"white"}, None),                      # "chân váy" ≠ "váy"
    ("tìm giày", {"sneaker", "formal_shoe", "heels", "flats", "boot"}, set(), None),  # "giày" không gồm dép
    ("dép nữ", {"sandal", "flipflop"}, set(), {"Women", "Unisex"}),
    ("áo sơ mi trắng cho bé trai", {"shirt"}, {"white"}, {"Boys"}),
    ("áo thun xanh", {"tshirt"}, {"blue", "green"}, None),               # "xanh" trơn: chưa rõ → cả hai
])
def test_parse_query(q, kinds, colors, genders):
    p = parse_query(q)
    assert p.kinds == kinds and p.colors == colors and p.genders == genders


def test_product_kind_prefers_specific_title_noun():
    assert product_kinds("Rocia Women Black Flats", "Heels") == {"flats"}        # tiêu đề thắng nhãn sai
    assert product_kinds("Lotto Men Black Shoes", "Casual Shoes") == {"sneaker"}  # "shoes" chung → articleType
    assert product_kinds("Nike Men Navy Short", None, "bottom") == {"shorts"}
    assert product_kinds("Nike Men Short Sleeve T-shirt", None, "top") == {"tshirt"}  # danh từ CUỐI tiêu đề EN
    assert product_kinds("Áo khoác dù nam chống nắng", None, "outerwear") == {"jacket"}  # danh từ ĐẦU tiêu đề VI
    assert title_colors("Áo Khoác Jeans Xanh Đen Trơn") == {"blue"}
    assert title_colors("Highlander Men Grey Shirt") == {"grey"}


def _cat() -> pd.DataFrame:
    rows = [("j1", "Just Natural Men Olive Jacket", "outerwear", "Men", ["Olive"]),
            ("j2", "Nike Men Blue Jacket", "outerwear", "Men", ["Blue"]),
            ("j3", "Elle Women Black Jacket", "outerwear", "Women", ["Black"]),
            ("s1", "Puma Men Green T-shirt", "top", "Men", ["Green"]),
            ("s2", "Arrow Men Green Shirt", "top", "Men", ["Green"]),
            ("d1", "Tonga Women Green Dress", "dress", "Women", ["Green"]),
            ("x1", "Áo khoác kaki xanh rêu nam", "outerwear", "Men", [])]
    return pd.DataFrame([{"product_id": p, "title": t, "category": "", "brand": None, "price": None, "currency": None,
                          "colors": c, "sizes": [], "description": None, "specs": {}, "image_paths": [],
                          "product_type": "clothing", "sub_category": s, "gender": g} for p, t, s, g, c in rows])


def test_green_jacket_never_padded_with_other_kinds():
    ps = PreciseSearcher(_cat())
    items, info = ps.search_with_info("áo khoác màu xanh lá cây", k=10)
    exact = [h["product_id"] for h in items if h["match"] == "exact"]
    assert set(exact) == {"j1", "x1"}
    assert {h["product_id"] for h in items} <= {"j1", "j2", "j3", "x1"}   # không lẫn áo thun / sơ mi / váy
    assert all(h["match"] == "related" for h in items if h["product_id"] in {"j2", "j3"})
    assert "chỉ có 2" in describe(info) and "khác màu" in describe(info)


def test_gender_filter_and_missing_kind():
    ps = PreciseSearcher(_cat())
    assert {h["product_id"] for h in ps.search("áo khoác nữ", 10)} == {"j3"}
    items, info = ps.search_with_info("quần jean", 10)
    assert items == [] and "chưa có" in describe(info)


def test_hits_carry_match_labels_instead_of_score_meaning():
    ps = PreciseSearcher(_cat())
    items = ps.search("áo khoác xanh lá nam", k=10)
    by = {h["product_id"]: h["match_labels"] for h in items}
    assert by["j1"] == ["✓ áo khoác", "✓ xanh lá", "✓ nam"]
    assert by["j2"] == ["✓ áo khoác", "⚠ khác màu: xanh dương", "✓ nam"]
    assert all(h["score_kind"] == "text_rank" for h in items)


def test_gradio_card_shows_match_labels_for_text_and_similarity_for_image():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "02_TuanDat" / "app"))
    from components import card_fields, render_card_html

    text_item = {"title": "Jacket", "score": 0.17, "match": "related", "match_labels": ["✓ áo khoác", "⚠ khác màu: đen"]}
    assert card_fields(text_item)["score"] == "✓ áo khoác · ⚠ khác màu: đen"
    assert "Gợi ý" in render_card_html(text_item) and "17%" not in render_card_html(text_item)
    assert card_fields({"title": "x", "score": 0.87})["score"] == "Tương đồng 87%"   # ảnh: giữ % tương đồng
