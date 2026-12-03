# repo: src/msa/store/scope.py
"""Mở rộng phạm vi kinh doanh của app (quyết định của chủ dự án ngày 01/12/2026, mục B – phương án 1):

Trang sức, phụ kiện tóc, tất / vớ, khẩu trang của ViMRHP (taxonomy v1 của Trung xếp `out_of_scope`) được bán như
**phụ kiện**. Vẫn ngoài phạm vi: đồ lót, đồ ngủ, dù, keo dán giày, khăn lau kính, huy hiệu, hình xăm dán, dụng cụ bấm
lỗ tai, ống tay / găng tay chống nắng, đồng hồ (đã loại từ đầu).
Áp dụng ở `scripts/build_catalog.py` (dựng mới) và `scripts/expand_scope.py` (chuyển DB đang có, giữ review người dùng).
"""
from __future__ import annotations

import re
import unicodedata

# (regex trên tiêu đề chữ thường có dấu, sub_category mới) – xét theo thứ tự; loại trừ xét trước
EXCLUDE = r"dụng cụ bấm|bấm lỗ tai|huy hiệu|hình xăm|khăn lau kính|keo dán|\bdù\b|ống tay|găng tay|áo lót|áo ngực|bộ ngủ|quần ngủ|pijama|pyjama"
RULES: list[tuple[str, str]] = [
    (r"bông tai|khuyên tai|hoa tai|khuyên tròn|khuyên nam|khuyên nữ|earring", "jewelry"),
    (r"nhẫn", "jewelry"),
    (r"dây chuyền|vòng cổ|mặt dây", "jewelry"),
    (r"vòng tay|lắc tay", "jewelry"),
    (r"kẹp tóc|dây buộc tóc|buộc tóc|cột tóc|băng đô|scrunchie|dán tóc|cố định tóc|phụ kiện tóc|cài tóc|bờm", "hair_accessory"),
    (r"(?<!\w)(tất|vớ)(?!\w)", "socks"),
    (r"khẩu trang", "mask"),
]
NEW_SUBS = {"jewelry": "trang sức", "hair_accessory": "phụ kiện tóc", "socks": "tất / vớ", "mask": "khẩu trang"}


def expanded_sub(title: str | None) -> str | None:
    """sub_category phụ kiện mới nếu SP thuộc phần phạm vi mở rộng; None nếu vẫn ngoài phạm vi."""
    t = unicodedata.normalize("NFC", title or "").lower()
    if re.search(EXCLUDE, t):
        return None
    for pat, sub in RULES:
        if re.search(pat, t):
            return sub
    return None
