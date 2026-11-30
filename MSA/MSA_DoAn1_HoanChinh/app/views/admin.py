# repo: app/views/admin.py
"""Quản trị dữ liệu: kiểm SQLite ⇄ Chroma, sửa lệch nhanh, đồng bộ lại toàn bộ, nhật ký thao tác review."""
from __future__ import annotations

import json

import streamlit as st

from msa import paths
from resources import db_con, get_review_service

st.title("⚙️ Quản trị dữ liệu")
con = db_con()
svc = get_review_service()

q = lambda s: con.execute(s).fetchone()[0]  # noqa: E731
c = st.columns(4)
c[0].metric("Sản phẩm", f"{q('SELECT COUNT(*) FROM products'):,}".replace(",", "."))
c[1].metric("Review active", f"{q('SELECT COUNT(*) FROM reviews WHERE is_deleted=0'):,}".replace(",", "."))
c[2].metric("Review nhóm thêm", q("SELECT COUNT(*) FROM reviews WHERE source='user' AND is_deleted=0"))
c[3].metric("Review đã xoá (mềm)", q("SELECT COUNT(*) FROM reviews WHERE is_deleted=1"))
st.caption(f"Collection Chroma: `{svc.store.name}` · embedder: `{getattr(svc.store.embedder, 'name', '?')}`")

st.subheader("Kiểm tra đồng bộ")
b1, b2, b3 = st.columns(3)
if b1.button("🔍 Kiểm tra SQLite ⇄ Chroma", use_container_width=True):
    st.session_state["_check"] = svc.check()
if b2.button("🩹 Sửa lệch nhanh", use_container_width=True, help="Chỉ thêm vector thiếu / xoá vector mồ côi"):
    st.session_state["_check"] = svc.repair()
if b3.button("🔄 Đồng bộ lại toàn bộ", use_container_width=True, type="primary",
             help="Mã hoá lại mọi review active (~6 phút với e5-small trên 2 luồng)"):
    bar = st.progress(0.0, "Bắt đầu…")
    st.session_state["_check"] = svc.resync_all(progress=lambda f, m: bar.progress(f, m))
if res := st.session_state.get("_check"):
    (st.success if res["ok"] else st.error)(
        f"SQLite active: {res['n_active_sqlite']} · vector Chroma: {res['n_vectors_chroma']} · thiếu "
        f"{res['n_missing_vectors']} · mồ côi {res['n_orphan_vectors']}" + (" → KHỚP" if res["ok"] else " → LỆCH"))
    st.json(res, expanded=False)

st.subheader("Nhật ký thao tác review (20 dòng cuối)")
log = paths.runtime_dir() / "logs" / "review_ops.jsonl"
if log.exists():
    lines = log.read_text(encoding="utf-8").splitlines()[-20:]
    st.dataframe([json.loads(l) for l in reversed(lines)], use_container_width=True)
else:
    st.caption("Chưa có thao tác nào.")
