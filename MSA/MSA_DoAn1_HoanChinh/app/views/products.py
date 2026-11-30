# repo: app/views/products.py
"""Trang danh sách SP: lọc nguồn / nhóm / loại / màu / có review, tìm theo tên, phân trang, ảnh + số review."""
from __future__ import annotations

import math

import streamlit as st

from msa.store.catalog import ProductFilter, filter_options, list_products, vi
from resources import db_con
from ui_common import open_product, product_caption, show_image, source_badge, stars

PAGE_SIZE = 24
COLS = 4

con = db_con()
st.title("🛍️ Sản phẩm")

with st.sidebar:
    st.header("Bộ lọc")
    opts = filter_options(con)
    sources = st.multiselect("Nguồn", opts["source"], format_func=vi, key="f_source")
    ptypes = st.multiselect("Nhóm", opts["product_type"], format_func=vi, key="f_type")
    subs_opts = filter_options(con, sources, ptypes)["sub_category"]
    subs = st.multiselect("Loại", subs_opts, format_func=vi, key="f_sub")
    colors = st.multiselect("Màu", opts["color"], format_func=vi, key="f_color")
    rv = st.radio("Review", ["Tất cả", "Có review", "Chưa có review"], horizontal=True, key="f_rv")
    q = st.text_input("Tìm theo tên", key="f_q")

f = ProductFilter(sources=sources, product_types=ptypes, sub_categories=[s for s in subs if s in subs_opts],
                  colors=colors, has_reviews={"Có review": True, "Chưa có review": False}.get(rv), title_query=q)
sig = repr(f)
if st.session_state.get("_filter_sig") != sig:  # đổi bộ lọc → về trang 1
    st.session_state["_filter_sig"] = sig
    st.session_state["page_no"] = 1

_, total = list_products(con, f, 1, 1)
n_pages = max(1, math.ceil(total / PAGE_SIZE))
c1, c2 = st.columns([3, 1])
c1.caption(f"{total:,} sản phẩm khớp bộ lọc".replace(",", "."))
page = c2.number_input("Trang", 1, n_pages, key="page_no", help=f"{n_pages} trang")
rows, _ = list_products(con, f, int(page), PAGE_SIZE)

if not rows:
    st.info("Không có sản phẩm nào khớp bộ lọc.")
for i in range(0, len(rows), COLS):
    for col, p in zip(st.columns(COLS), rows[i:i + COLS]):
        with col.container(border=True, height=330):
            show_image(p["image_path"], width=120)
            st.markdown(f"**{p['title'][:70]}{'…' if len(p['title']) > 70 else ''}**")
            st.caption(product_caption(p))
            n = p["n_reviews"]
            st.markdown(f"{source_badge(p['source'])} " + (f"{stars(p['avg_rating'])} · **{n}** review" if n
                                                             else "chưa có review"))
            if not p["in_scope"]:
                st.caption("⚠️ Ngoài phạm vi kinh doanh (4 nhóm)")
            if st.button("Xem chi tiết", key=f"open_{p['product_id']}", use_container_width=True):
                open_product(p["product_id"])
st.caption(f"Trang {int(page)}/{n_pages}")
