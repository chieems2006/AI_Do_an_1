# repo: app/views/chat.py
"""Trang trợ lý: chat bằng chữ, ảnh, hoặc cả hai; nhớ SP đang bàn + kết quả gần nhất ("cái thứ 2", "đôi vừa rồi").

Mỗi câu trả lời hiện nhãn nguồn (Từ dữ liệu cửa hàng / Trả lời bởi Gemini / Thông báo hệ thống), route, thời gian.
"""
from __future__ import annotations

import uuid

import pandas as pd
import streamlit as st

from msa.store import db
from msa.store.catalog import vi
from resources import db_con, get_agent, get_qa
from ui_common import SOURCE_LABEL, open_product, show_image

st.title("🤖 Trợ lý mua sắm")
ss = st.session_state
ss.setdefault("chat", [])
ss.setdefault("agent_session", {})
ss.setdefault("session_id", uuid.uuid4().hex)

agent = get_agent()
con = db_con()

with st.sidebar:
    st.subheader("Phiên hội thoại")
    cur = ss.agent_session.get("current_product_id")
    p = db.get_product(con, cur) if cur else None
    st.caption("SP đang bàn: " + (f"**{p['title'][:60]}**" if p else "chưa có"))
    st.caption(f"Kết quả gần nhất: {len(ss.agent_session.get('last_results') or [])} SP")
    if ss.agent_session.get("pending_question"):
        st.caption(f"Đang chờ chọn SP cho câu hỏi: “{ss.agent_session['pending_question']}”")
    b = get_qa().breaker.status()
    st.caption("Gemini: " + (f"⏸️ tạm ngắt {b['seconds_left']:.0f}s (lỗi gần nhất: {str(b['last_error'])[:60]})"
                             if b["open"] else "sẵn sàng"))
    if st.button("🗑️ Xoá hội thoại", use_container_width=True):
        ss.chat, ss.agent_session = [], {}
        st.rerun()
    st.caption("Gợi ý: “tìm giày sneaker trắng cho nam”, “so sánh cái thứ 1 và thứ 2”, “đôi thứ 2 đi có êm không”, "
               "hoặc gửi ảnh kèm câu hỏi “áo này vải có dày không?”.")


def _push(resp: dict) -> None:
    ss.chat.append({"role": "assistant", "resp": resp})


def _choose(pid: str) -> None:
    _push(agent.choose(pid, ss.agent_session))


def _focus(pid: str) -> None:
    ss.agent_session["current_product_id"] = pid
    ss.agent_session.pop("pending_question", None)
    _push(agent._resp("qa", "system", "Đã chọn sản phẩm này. Bạn muốn hỏi gì về nó?",
                      items=agent._items([{"product_id": pid}], with_score=False)))


def render(resp: dict, key: str) -> None:
    from msa.rag.grounded import format_citation

    st.markdown(SOURCE_LABEL.get(resp["label"], resp["label"]))
    st.markdown(resp["answer"])
    items = resp.get("items") or []
    if items:
        cols = st.columns(min(len(items), 5))
        for i, (col, it) in enumerate(zip(cols * 2, items)):
            with col.container(border=True):
                show_image(it.get("image_path"), width=110)
                st.caption(f"**{i + 1}.** {it['title'][:55]}")
                meta = [vi(it.get("product_type"))]
                if it.get("match_labels"):  # tìm bằng chữ: nhãn khớp loại / màu / giới tính thay cho điểm
                    st.caption(" · ".join(it["match_labels"]))
                elif "score" in it:  # tìm bằng ảnh: cosine DINOv2 = độ tương đồng hình ảnh
                    meta.append(f"tương đồng ảnh {it['score'] * 100:.0f}%")
                meta.append(f"{it.get('n_reviews', 0)} review")
                st.caption(" · ".join(meta))
                if resp.get("needs_choice"):
                    st.button("Chọn", key=f"ch_{key}_{it['product_id']}", on_click=_choose, args=(it["product_id"],),
                              use_container_width=True, type="primary")
                elif len(items) > 1:
                    st.button("Hỏi về SP này", key=f"fo_{key}_{it['product_id']}", on_click=_focus,
                              args=(it["product_id"],), use_container_width=True)
                if st.button("Chi tiết", key=f"op_{key}_{it['product_id']}", use_container_width=True):
                    open_product(it["product_id"])
    if resp.get("table"):
        t = resp["table"]
        st.dataframe(pd.DataFrame({r["label"]: [str(r["values"][c]) for c in t["columns"]] for r in t["rows"]},
                                  index=[f"SP {i + 1}" for i in range(len(t["columns"]))]).T, use_container_width=True)
    if resp.get("citations"):
        with st.container(border=True):
            st.caption("Nguồn trích dẫn")
            for c in resp["citations"]:
                st.markdown(f"**[{c['n']}]** " + format_citation(c).replace("*", "\\*"))
    meta = [f"route: `{resp['route']}`"]
    if resp.get("stage"):
        meta.append(f"phân loại: {resp['stage']}")
    meta.append(f"{resp.get('latency_ms', 0):.0f} ms")
    if resp.get("qa_mode"):
        meta.append({"llm": "tổng hợp từ review", "extractive": "trích nguyên văn (không LLM)",
                     "no_reviews": "chưa có review"}.get(resp["qa_mode"], resp["qa_mode"]))
    if resp.get("cached"):
        meta.append("từ cache")
    if resp.get("gate"):
        g = resp["gate"]
        meta.append(f"top1 {g['top1']:.3f} / khoảng cách {g['gap']:.3f}")
    st.caption(" · ".join(meta))


for i, m in enumerate(ss.chat):
    with st.chat_message(m["role"]):
        if m["role"] == "user":
            if m.get("image"):
                st.image(m["image"], width=160)
            if m.get("text"):
                st.markdown(m["text"])
        else:
            render(m["resp"], key=f"{i}_{m['resp']['request_id'][:8]}")

msg = st.chat_input("Nhắn cho trợ lý… (có thể đính kèm 1 ảnh)", accept_file=True,
                    file_type=["jpg", "jpeg", "png", "webp"])
if msg:
    text = (msg.text or "").strip()
    img = msg.files[0].getvalue() if msg.files else None
    if text or img:
        ss.chat.append({"role": "user", "text": text, "image": img})
        with st.spinner("Đang xử lý…"):
            _push(agent.handle(text or None, img, ss.agent_session, session_id=ss.session_id))
        st.rerun()
