# repo: app/main.py
"""App demo MSA – chạy:  streamlit run app/main.py   (ở thư mục gốc dự án, dùng .venv).

Đường dẫn dữ liệu lấy từ biến môi trường MSA_* (tự nạp từ .env, không đọc key – key do LLMGateway tự đọc).
"""
from __future__ import annotations

import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
for p in (APP_DIR, APP_DIR.parent / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from msa.paths import load_env_paths  # noqa: E402

load_env_paths()

import streamlit as st  # noqa: E402

st.set_page_config(page_title="MSA – Trợ lý mua sắm thời trang", page_icon="👟", layout="wide")

pages = [
    st.Page("views/shop.py", title="Cửa hàng", icon="🏬", default=True),
    st.Page("views/chat.py", title="Trợ lý", icon="🤖"),
    st.Page("views/products.py", title="Sản phẩm", icon="🛍️"),
    st.Page("views/product_detail.py", title="Chi tiết & review", icon="📝"),
    st.Page("views/admin.py", title="Quản trị dữ liệu", icon="⚙️"),
]
st.navigation(pages).run()
