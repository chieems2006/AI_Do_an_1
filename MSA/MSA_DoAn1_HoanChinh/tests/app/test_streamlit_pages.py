"""Giai đoạn 2 – smoke test giao diện Streamlit (AppTest, không mở trình duyệt) trên DB tổng hợp + DummyEmbedder.

Kiểm: trang danh sách hiện SP + lọc; trang chi tiết thêm review qua form → có trong SQLite và Chroma;
form thiếu tên bị chặn; trang quản trị kiểm đồng bộ.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    from msa.store import db

    d = tmp_path_factory.mktemp("app")
    mp = pytest.MonkeyPatch()
    for k, v in {"MSA_DB_PATH": d / "t.sqlite", "MSA_CHROMA_DIR": d / "chroma", "MSA_RUNTIME_DIR": d / "rt",
                 "MSA_REVIEW_EMBEDDER": "dummy", "MSA_LLM_MOCK": "1", "MSA_UNIFIED_INDEX": d / "khong_co_index",
                 "MSA_REQUEST_LOG": d / "logs" / "requests.jsonl"}.items():
        mp.setenv(k, str(v))
    con = db.connect(d / "t.sqlite")
    prods = [{"product_id": f"p{i}", "source": "fpi" if i % 2 else "vimrhp", "title": f"Giày test {i}",
              "product_type": "footwear", "sub_category": "sneaker", "color": "black", "gender": "Men",
              "image_path": None, "has_reviews": 0, "in_scope": 1} for i in range(30)]
    with db.transaction(con):
        db.insert_products(con, prods)
        db.insert_reviews(con, [{"review_id": "r0", "product_id": "p0", "author_name": db.ANON_SHOPEE, "rating": 5,
                                 "text": "đẹp", "created_at": "2024-01-01", "updated_at": "2024-01-01",
                                 "source": "vimrhp"}])
        db.refresh_has_reviews(con)
    for p in (str(APP), str(ROOT / "src")):
        if p not in sys.path:
            sys.path.insert(0, p)
    import resources

    def _clear():
        resources._local.__dict__.clear()
        for f in (resources.get_review_service, resources.get_gateway, resources.get_qa, resources.get_visual,
                  resources.get_agent):
            f.clear()

    _clear()
    yield con
    _clear()
    mp.undo()


def _run(page: str, **state):
    at = st_testing.AppTest.from_file(str(APP / "views" / page), default_timeout=60)
    for k, v in state.items():
        at.session_state[k] = v
    return at.run()


def test_products_page_lists_and_filters(env):
    at = _run("products.py")
    assert not at.exception
    assert "30 sản phẩm" in at.caption[0].value
    assert len([b for b in at.button if b.label == "Xem chi tiết"]) == 24  # 24 SP/trang
    at.sidebar.multiselect(key="f_source").select("vimrhp").run()
    assert "15 sản phẩm" in at.caption[0].value


def test_detail_page_add_review_and_validation(env):
    from msa.store import db

    at = _run("product_detail.py", product_id="p3")
    assert not at.exception and any("Review (0)" in s.value for s in at.subheader)
    at.text_area[0].input("Đế giày rất bám, đi mưa không trơn")
    next(b for b in at.button if b.label == "Lưu review").click().run()  # thiếu tên
    assert any("tên người review" in e.value for e in at.error)
    next(t for t in at.text_input if t.label.startswith("Tên")).input("Hà")
    at.text_area[0].input("Đế giày rất bám, đi mưa không trơn")
    next(b for b in at.button if b.label == "Lưu review").click().run()
    assert not at.exception
    rows = db.active_reviews(env, "p3")
    assert len(rows) == 1 and rows[0]["author_name"] == "Hà"
    import resources

    svc = resources.get_review_service()
    assert svc.store.get([rows[0]["review_id"]])["ids"] and svc.check()["n_missing_vectors"] == 1  # r0 chưa mã hoá
    assert any("Review (1)" in s.value for s in at.subheader)


def test_admin_page_check_and_repair(env):
    at = _run("admin.py")
    assert not at.exception
    next(b for b in at.button if "Sửa lệch" in b.label).click().run()
    assert any("KHỚP" in s.value for s in at.success)


def test_detail_page_qa_box_guard_refuses_uncited_mock_answer(env):
    """Gateway mock trả '[MOCK] …' không trích review_id → guard phải từ chối, không hiện câu bịa."""
    at = _run("product_detail.py", product_id="p0")
    q = next(t for t in at.text_input if t.label == "Câu hỏi")
    q.input("Giày có đẹp không?")
    next(b for b in at.button if b.label == "Hỏi").click().run()
    assert not at.exception
    md = " ".join(m.value for m in at.markdown)
    assert "Hiện chưa có review nào nói về" in md and "[MOCK]" not in md
    assert any("route: `qa`" in c.value for c in at.caption)


def test_detail_page_qa_box_no_reviews(env):
    at = _run("product_detail.py", product_id="p5")
    next(t for t in at.text_input if t.label == "Câu hỏi").input("Có êm không?")
    next(b for b in at.button if b.label == "Hỏi").click().run()
    md = " ".join(m.value for m in at.markdown)
    assert "chưa có review nào" in md and "Thông báo hệ thống" in md


def test_chat_page_text_turns_with_memory_and_log(env):
    import json
    import os

    at = _run("chat.py")
    assert not at.exception
    at.chat_input[0].set_value("tìm giày test cho nam").run()
    assert not at.exception
    md = " ".join(m.value for m in at.markdown)
    assert "sản phẩm phù hợp" in md and "Từ dữ liệu cửa hàng" in md
    assert any("route: `search`" in c.value for c in at.caption)
    at.chat_input[0].set_value("chào shop").run()   # gateway mock → nhãn Gemini
    md = " ".join(m.value for m in at.markdown)
    assert "Trả lời bởi Gemini" in md
    recs = [json.loads(l) for l in open(os.environ["MSA_REQUEST_LOG"], encoding="utf-8")]
    assert [r["route"] for r in recs][-2:] == ["search", "gemini_chitchat"]
