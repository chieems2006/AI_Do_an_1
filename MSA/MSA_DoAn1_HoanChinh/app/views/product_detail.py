# repo: app/views/product_detail.py
"""Trang chi tiết SP: thông tin + xem / thêm / sửa / xoá (mềm) review; mỗi thao tác đồng bộ ngay Chroma, BM25, cache."""
from __future__ import annotations

import math

import streamlit as st

from msa.store import db
from msa.store.catalog import product_reviews, vi
from msa.store.review_service import ReviewSyncError, ReviewValidationError
from resources import db_con, get_qa, get_review_service
from ui_common import product_caption, render_answer, show_image, source_badge, stars

PAGE_SIZE = 10
PRODUCTS_PAGE = "views/products.py"
con = db_con()

pid = st.query_params.get("pid") or st.session_state.get("product_id")
if not pid:
    st.info("Chọn một sản phẩm ở trang **Sản phẩm** để xem chi tiết.")
    if st.button("← Về danh sách sản phẩm"):
        st.switch_page(PRODUCTS_PAGE)
    st.stop()
p = db.get_product(con, pid)
if p is None:
    st.error(f"Không tìm thấy sản phẩm `{pid}`.")
    st.stop()
st.query_params["pid"] = pid
st.session_state["product_id"] = pid

svc = get_review_service()  # nạp model 1 lần (cache_resource)

# ------------------------------------------------------------------ thông báo của thao tác trước (sau st.rerun)
if msg := st.session_state.pop("_flash", None):
    getattr(st, msg[0])(msg[1])

if st.button("← Danh sách sản phẩm"):
    st.switch_page(PRODUCTS_PAGE)
c_img, c_info = st.columns([1, 2])
with c_img:
    show_image(p["image_path"], width=260)
with c_info:
    st.subheader(p["title"])
    st.markdown(f"{source_badge(p['source'])} · `{p['product_id']}`")
    st.caption(product_caption(p))
    if p.get("brand"):
        st.caption(f"Thương hiệu: {p['brand']}")
    if not p["in_scope"]:
        st.warning("Sản phẩm thuộc nhóm ngoài phạm vi kinh doanh (cửa hàng chỉ có giày dép, quần áo, mũ, phụ kiện).")
    if p.get("source_url"):
        st.caption(f"[Nguồn gốc dữ liệu]({p['source_url']})")
    st.caption("Dữ liệu không có giá, size, tồn kho.")

_, total = product_reviews(con, pid, 1, 1)
avg = con.execute("SELECT AVG(rating) FROM reviews WHERE product_id=? AND is_deleted=0", (pid,)).fetchone()[0]

# ------------------------------------------------------------------ hỏi đáp về SP (Module 2)
st.divider()
st.subheader("💬 Hỏi về sản phẩm này")
with st.form(f"ask_{pid}"):
    question = st.text_input("Câu hỏi", placeholder="Ví dụ: Vải có dày không? Đi có êm chân không?")
    asked = st.form_submit_button("Hỏi", type="primary")
if asked and question.strip():
    with st.spinner("Đang tìm review liên quan…"):
        st.session_state[f"qa_{pid}"] = get_qa().answer(question.strip(), pid)
if ans := st.session_state.get(f"qa_{pid}"):
    render_answer(ans)

st.divider()
st.subheader(f"Review ({total})" + (f" · {stars(avg)} {avg:.2f}/5" if avg else ""))


def _flash(kind: str, text: str) -> None:
    st.session_state["_flash"] = (kind, text)


def _timing(res: dict) -> str:
    t = res["timing_ms"]
    return (f"{t['total_ms'] + t.get('embed_ms', 0):.0f} ms (mã hoá {t.get('embed_ms', 0):.0f}, SQLite "
            f"{t['sqlite_ms']:.0f}, Chroma {t['chroma_ms']:.0f}, BM25 {t['bm25_ms']:.1f}, cache {t['cache_ms']:.1f})")


# ------------------------------------------------------------------ thêm review
with st.expander("➕ Thêm review", expanded=(total == 0)):
    if total == 0:
        st.info("Sản phẩm này chưa có review nào. Hãy thêm review đầu tiên – trợ lý sẽ dùng ngay để trả lời câu hỏi.")
    with st.form("add_review", clear_on_submit=True):
        name = st.text_input("Tên người review *", max_chars=80)
        rating = st.select_slider("Số sao *", options=[1, 2, 3, 4, 5], value=5)
        text = st.text_area("Nội dung *", max_chars=2000, height=100)
        if st.form_submit_button("Lưu review", type="primary"):
            try:
                res = svc.add_review(pid, name, rating, text)
                _flash("success", f"Đã thêm review `{res['review']['review_id']}` và đồng bộ chỉ mục: {_timing(res)}.")
                st.rerun()
            except ReviewValidationError as e:
                st.error(str(e))
            except ReviewSyncError as e:
                st.error(f"❌ {e}")


# ------------------------------------------------------------------ xoá (hộp xác nhận)
@st.dialog("Xoá review?")
def confirm_delete(r: dict) -> None:
    st.write(f"**{r['author_name']}** · {stars(r['rating'])} · `{r['review_id']}`")
    st.caption(r["text"][:300])
    st.caption("Xoá mềm: review được ẩn khỏi trang và khỏi chỉ mục tìm kiếm của trợ lý.")
    c1, c2 = st.columns(2)
    if c1.button("Xoá", type="primary", use_container_width=True):
        try:
            res = svc.delete_review(r["review_id"])
            _flash("success", f"Đã xoá review `{r['review_id']}`: {_timing(res)}.")
        except (ReviewValidationError, ReviewSyncError) as e:
            _flash("error", f"❌ {e}")
        st.rerun()
    if c2.button("Huỷ", use_container_width=True):
        st.rerun()


# ------------------------------------------------------------------ danh sách review
if total:
    c1, c2 = st.columns([2, 1])
    sort = c1.selectbox("Sắp xếp", ["newest", "oldest", "rating_desc", "rating_asc"],
                        format_func={"newest": "Mới nhất", "oldest": "Cũ nhất", "rating_desc": "Sao cao → thấp",
                                     "rating_asc": "Sao thấp → cao"}.get, key=f"sort_{pid}")
    n_pages = max(1, math.ceil(total / PAGE_SIZE))
    page = c2.number_input("Trang", 1, n_pages, key=f"rv_page_{pid}")
    rows, _ = product_reviews(con, pid, int(page), PAGE_SIZE, sort)
    editing = st.session_state.get("editing")
    for r in rows:
        with st.container(border=True):
            h1, h2 = st.columns([5, 1])
            h1.markdown(f"**{r['author_name']}** · {stars(r['rating'])} · `{r['review_id']}` · "
                        f"{source_badge(r['source'])} · {r['created_at'][:10]}"
                        + (" · *(đã sửa)*" if r["updated_at"] != r["created_at"] else ""))
            with h2:
                b1, b2 = st.columns(2)
                if r["source"] == "user" and b1.button("✏️", key=f"e_{r['review_id']}", help="Sửa"):
                    st.session_state["editing"] = r["review_id"]
                    st.rerun()
                if b2.button("🗑️", key=f"d_{r['review_id']}", help="Xoá"):
                    confirm_delete(r)
            if editing == r["review_id"]:
                with st.form(f"edit_{r['review_id']}"):
                    n2 = st.text_input("Tên người review *", r["author_name"], max_chars=80)
                    s2 = st.select_slider("Số sao *", [1, 2, 3, 4, 5], value=r["rating"])
                    t2 = st.text_area("Nội dung *", r["text"], max_chars=2000)
                    c_s, c_c = st.columns(2)
                    if c_s.form_submit_button("Lưu thay đổi", type="primary"):
                        try:
                            res = svc.update_review(r["review_id"], n2, s2, t2)
                            st.session_state.pop("editing", None)
                            _flash("success", f"Đã cập nhật `{r['review_id']}`: {_timing(res)}.")
                            st.rerun()
                        except (ReviewValidationError, ReviewSyncError) as e:
                            st.error(str(e))
                    if c_c.form_submit_button("Huỷ"):
                        st.session_state.pop("editing", None)
                        st.rerun()
            else:
                st.write(r["text"])
