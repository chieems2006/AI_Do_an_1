# repo: app/views/shop.py
"""Trang Cửa hàng: SP của bộ sưu tập (mặc định 400 ảnh dataset_quan_ao_mu_giay) – tìm chính xác, xem, mở trang review.

Số review / điểm TB đọc SỐNG từ SQLite (review vừa thêm / sửa / xoá ở trang chi tiết hiện ngay khi quay lại).
"""
from __future__ import annotations

import math

import streamlit as st

from msa.api.product_query import describe
from msa.store import db
from msa.store.catalog import COLLECTION_FOLDER_VI, collection_products
from resources import db_con, get_precise
from ui_common import open_product, product_caption, show_image, stars

PAGE_SIZE = 20
COLS = 5
con = db_con()

cols = db.collection_names(con)
st.title("🏬 Cửa hàng")
if not cols:
    st.info("Chưa có bộ sưu tập nào. Chạy `python scripts/import_extra_images.py --src <thư mục>` rồi "
            "`python scripts/tag_collection.py`.")
    st.stop()
names = [n for n, _ in cols]
name = names[0] if len(names) == 1 else st.selectbox("Bộ sưu tập", names, key="shop_col")
n_total = dict(cols)[name]
n_rev = con.execute("SELECT COUNT(*) FROM reviews r JOIN collections c ON c.product_id=r.product_id "
                    "WHERE c.name=? AND r.is_deleted=0", (name,)).fetchone()[0]
n_has = con.execute("SELECT COUNT(*) FROM collections c JOIN products p ON p.product_id=c.product_id "
                    "WHERE c.name=? AND p.has_reviews=1", (name,)).fetchone()[0]
st.caption(f"Bộ **{name}**: {n_total} sản phẩm · {n_has} sản phẩm đã có review · {n_rev} review. "
           "Bấm **Xem & review** để đọc, thêm, sửa, xoá review và hỏi trợ lý AI về sản phẩm.")

c1, c2, c3, c4 = st.columns([3, 2, 1.4, 1.4])
q = c1.text_input("Tìm sản phẩm", placeholder="vd: áo khoác xanh lá, quần jean nam, giày cao gót đen",
                  key="shop_q")
folder = c2.segmented_control("Loại", ["Tất cả"] + list(COLLECTION_FOLDER_VI), default="Tất cả",
                              format_func=lambda f: COLLECTION_FOLDER_VI.get(f, f), key="shop_folder")
rv = c3.selectbox("Review", ["Tất cả", "Có review", "Chưa có"], key="shop_rv")
sort = c4.selectbox("Sắp xếp", ["folder", "reviews", "rating", "title"], key="shop_sort",
                    format_func={"folder": "Mặc định", "reviews": "Nhiều review", "rating": "Điểm cao",
                                 "title": "Tên A–Z"}.get, disabled=bool(q.strip()))
folder = None if folder in (None, "Tất cả") else folder
has = {"Có review": True, "Chưa có": False}.get(rv)

ids = None
if q.strip():
    allowed = {r["product_id"] for r in collection_products(con, name, folder)}
    hits, info = get_precise().search_with_info(q.strip(), k=60, allowed_ids=allowed, max_related=10)
    ids = [h["product_id"] for h in hits]
    labels = {h["product_id"]: h.get("match_labels", []) for h in hits}
    st.info(describe(info).replace("trong cửa hàng", "trong bộ sưu tập").replace("Cửa hàng", "Bộ sưu tập"))
rows = collection_products(con, name, folder, ids=ids, has_reviews=has, sort=sort)

sig = (name, q, folder, rv, sort)
if st.session_state.get("_shop_sig") != sig:
    st.session_state["_shop_sig"] = sig
    st.session_state["shop_page"] = 1
n_pages = max(1, math.ceil(len(rows) / PAGE_SIZE))
page = int(st.session_state.get("shop_page", 1))
page = min(max(page, 1), n_pages)
if not rows:
    st.warning("Không có sản phẩm nào khớp.")
for i in range(0, min(PAGE_SIZE, len(rows) - (page - 1) * PAGE_SIZE), COLS):
    chunk = rows[(page - 1) * PAGE_SIZE + i:(page - 1) * PAGE_SIZE + i + COLS]
    for col, p in zip(st.columns(COLS), chunk):
        with col.container(border=True, height=360):
            show_image(p["image_path"], width=130)
            t = p["title"]
            st.markdown(f"**{t[:60]}{'…' if len(t) > 60 else ''}**")
            st.caption(product_caption(p))
            if ids is not None and labels.get(p["product_id"]):
                st.caption(" · ".join(labels[p["product_id"]]))
            n = p["n_reviews"]
            st.markdown(f"{stars(p['avg_rating'])} {p['avg_rating']:.1f} · **{n}** review" if n else "_chưa có review_")
            if st.button("Xem & review", key=f"shop_open_{p['product_id']}", use_container_width=True, type="primary"):
                open_product(p["product_id"])
if n_pages > 1:
    st.number_input(f"Trang (1–{n_pages})", 1, n_pages, key="shop_page")
