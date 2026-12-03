"""Đa dạng hoá top-k của TextSearcher (diversify=True): câu chung chung không dồn về 1 cụm, câu cụ thể giữ SP đúng."""
from __future__ import annotations

import pandas as pd

from msa.api.text_search import Filters, TextSearcher


def _cat() -> pd.DataFrame:
    rows = []
    # 6 SP gần như giống hệt (cùng hãng/màu/loại, trùng tiêu đề) – điểm cao nhất với "giày"
    for i in range(6):
        rows.append(("a%d" % i, "Catwalk Women Black Flats", "heel_flat*", "Women", ["Black"], "Catwalk"))
    rows += [("b1", "Nike Men White Sports Shoes", "sneaker", "Men", ["White"], "Nike"),
             ("b2", "Red Tape Men Brown Formal Shoes", "leather_shoe", "Men", ["Brown"], "Red Tape"),
             ("b3", "Puma Men Blue Casual Shoes", "sneaker", "Men", ["Blue"], "Puma"),
             ("b4", "Rocia Women Red Sandals", "sandal", "Women", ["Red"], "Rocia")]
    return pd.DataFrame([{
        "product_id": p, "title": t, "category": "", "brand": b, "price": None, "currency": None, "colors": c,
        "sizes": [], "description": None, "specs": {}, "image_paths": [], "product_type": "footwear",
        "sub_category": s, "gender": g} for p, t, s, g, c, b in rows])


def test_generic_query_is_diversified_and_default_unchanged():
    ts = TextSearcher(_cat())
    f = Filters(product_type="footwear")
    base = ts.search("giày", k=5, filters=f)
    div = ts.search("giày", k=5, filters=f, diversify=True)
    assert len(div) == 5 and len({h["product_id"] for h in div}) == 5
    assert len({h["title"] for h in div}) > len({h["title"] for h in base})
    assert len({h["sub_category"] for h in div}) >= 3
    assert base == ts.search("giày", k=5, filters=f)  # mặc định (diversify=False) giữ nguyên hành vi cũ


def test_specific_query_keeps_exact_product_first():
    ts = TextSearcher(_cat())
    assert ts.search("Red Tape Men Brown Formal Shoes", k=5, diversify=True)[0]["product_id"] == "b2"
