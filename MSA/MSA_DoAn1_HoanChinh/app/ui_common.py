# repo: app/ui_common.py
"""Thành phần giao diện dùng chung: ảnh SP, nhãn thuộc tính, hiển thị sao, điều hướng sang trang chi tiết."""
from __future__ import annotations

import streamlit as st

from msa import paths
from msa.store.catalog import vi

DETAIL_PAGE = "views/product_detail.py"


def stars(r: float | int | None) -> str:
    if r is None:
        return "chưa có đánh giá"
    n = int(round(float(r)))
    return "★" * n + "☆" * (5 - n)


def show_image(image_path: str | None, width: int = 160) -> None:
    p = paths.resolve_image(image_path)
    if p is not None and p.exists():
        st.image(str(p), width=width)
    else:
        st.caption("(không có ảnh)")


def product_caption(p: dict) -> str:
    parts = [vi(p["product_type"])]
    if p.get("sub_category") and p["sub_category"] != "unknown":
        parts.append(vi(p["sub_category"]))
    if p.get("color") and p["color"] not in ("unknown", None):
        parts.append(f"màu {vi(p['color'])}")
    if p.get("gender"):
        parts.append(p["gender"])
    return " · ".join(parts)


def open_product(product_id: str) -> None:
    st.session_state["product_id"] = product_id
    st.switch_page(DETAIL_PAGE)


SOURCE_LABEL = {"store": ":green-badge[Từ dữ liệu cửa hàng]", "gemini": ":violet-badge[Trả lời bởi Gemini]",
                "system": ":gray-badge[Thông báo hệ thống]"}
MODE_VI = {"llm": "tổng hợp từ review", "extractive": "trích nguyên văn review (không dùng LLM)",
           "no_reviews": "chưa có review", "error": "lỗi"}


def render_answer(r: dict) -> None:
    """Hiển thị 1 câu trả lời theo hợp đồng response: nhãn nguồn, nội dung, trích dẫn, route + thời gian."""
    from msa.rag.grounded import format_citation

    st.markdown(SOURCE_LABEL.get(r.get("label"), r.get("label", "")))
    st.markdown(r["answer"])
    if r.get("citations"):
        with st.container(border=True):
            st.caption("Nguồn trích dẫn")
            for c in r["citations"]:
                st.markdown(f"**[{c['n']}]** " + format_citation(c).replace("*", "\\*"))
    meta = [f"route: `{r.get('route')}`", f"{r.get('latency_ms', 0):.0f} ms"]
    if r.get("mode"):
        meta.append(MODE_VI.get(r["mode"], r["mode"]))
    if r.get("mode") == "llm" and r.get("llm"):
        meta.append(f"diễn đạt bởi {r['llm'].get('llm')}")
    if r.get("cached"):
        meta.append("từ cache")
    if r.get("guard") and r["guard"].get("dropped"):
        d = r["guard"]["dropped"]  # QA: số câu; tóm tắt: danh sách ý bị bỏ
        meta.append(f"guard bỏ {len(d) if isinstance(d, list) else d} {'ý' if isinstance(d, list) else 'câu'} không có nguồn")
    st.caption(" · ".join(meta))


def source_badge(source: str) -> str:
    return {"fpi": ":gray-badge[FPI]", "vimrhp": ":orange-badge[Shopee]", "user": ":blue-badge[Nhóm thêm]"}.get(
        source, source)
