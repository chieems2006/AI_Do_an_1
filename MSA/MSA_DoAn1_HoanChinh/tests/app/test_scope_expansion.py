"""Mở phạm vi 01/12/2026 (mục B phương án 1): trang sức / phụ kiện tóc / tất / khẩu trang = phụ kiện, tìm & route được."""
from __future__ import annotations

import pytest

from msa.agent.intent_clf import IntentRouter, LRIntentClassifier
from msa.api.product_query import parse_query, product_kinds
from msa.store.scope import expanded_sub


@pytest.mark.parametrize("title, sub", [
    ("Khuyên tai bạc nữ nụ đá tròn Bông tai bạc 925", "jewelry"),
    ("Nhẫn titan nữ không gỉ mạ vàng 18k", "jewelry"),
    ("Dây chuyền Lovito họa tiết hoa", "jewelry"),
    ("Set 10 Dây Buộc Tóc Cao Su Co Giãn", "hair_accessory"),
    ("Tất cổ cao Nữ trơn cao cấp 3 màu", "socks"),
    ("Khẩu trang chống nắng UPF 50+", "mask"),
    ("Áo lót không gọng nâng ngực", None),                       # vẫn ngoài phạm vi
    ("Dụng cụ bấm lỗ tai Neko … khuyên", None),
    ("Bộ 2 Ống Tay Chống Nắng, Găng Tay Chống Nắng", None),
])
def test_expanded_scope_rules(title, sub):
    assert expanded_sub(title) == sub


def test_parse_jewelry_queries_and_false_friends():
    assert parse_query("tìm các loại bông tai").kinds == {"earrings"}
    assert parse_query("trang sức").kinds == {"earrings", "ring", "necklace", "bracelet"}
    assert parse_query("tất cổ cao nữ").kinds == {"socks"}
    assert "socks" not in parse_query("tất cả giày nam").kinds          # "tất cả" ≠ tất (vớ)
    assert "earrings" not in parse_query("cho mình lời khuyên nên mua giày gì").kinds
    assert {"earrings", "handbag", "belt"} <= parse_query("tìm phụ kiện").kinds
    assert product_kinds("Khuyên Tai Chữ U Bằng Thép Titan", None, "jewelry") == {"earrings"}


@pytest.mark.parametrize("text, route", [
    ("tìm các loại bông tai", "search"), ("có khuyên tai nữ không", "search"), ("tìm phụ kiện", "search"),
    ("vòng tay", "search"), ("tất cả giày nam", "search"),
    ("vòng cổ bạc hợp mệnh gì", "gemini_ood"), ("shop có bán đồng hồ thông minh không?", "gemini_ood"),
])
def test_router_jewelry_in_scope(text, route):
    ir = IntentRouter(clf=LRIntentClassifier(), llm=None)
    assert ir.route(text, None, {"last_results": ["a", "b", "c"]})["route"] == route


def test_jewelry_question_about_current_product_goes_to_qa():
    """eval_router r019: hỏi về SP trang sức đang xem → qa (trước đây bị đẩy sang gemini_ood)."""
    ir = IntentRouter(clf=LRIntentClassifier(), llm=None)
    r = ir.route("dây chuyền lovito đeo lâu có bị đen không?", None, {"current_product_id": "shopee_23185215188"})
    assert r["route"] == "qa"
