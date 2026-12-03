# 11 – Kiểm thử và chất lượng

[← 10 Bảo mật & hiệu năng](10_BAO_MAT_VA_HIEU_NANG.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [12 – Kiểm toán kỹ thuật](12_KIEM_TOAN_KY_THUAT.md)

## 1. Khung kiểm thử

| Hạng mục | Giá trị | Nguồn |
|---|---|---|
| Framework | pytest 9.1.1 | `requirements.txt` |
| Cấu hình | `pytest.ini`: `testpaths = tests`, `pythonpath = src`, marker `live` (gọi Gemini thật, **bỏ qua mặc định** bằng `-m "not live"`), marker `realdata` | `pytest.ini` |
| Test UI | `streamlit.testing.v1.AppTest`: chạy trang không cần trình duyệt, trên DB tổng hợp + embedder giả | `tests/app/test_streamlit_pages.py` |
| Test API | `fastapi.testclient`, Gemini giả lập | `tests/integration/test_flows.py`, `conftest.py` |
| Đo độ phủ (coverage) | **Không cấu hình** (không có pytest-cov / `.coveragerc`) | – |
| CI tự động | **Không có** | – |

## 2. Danh sách test ở gốc dự án (161 test được thu thập)

| File | Số test | Kiểm điều gì |
|---|---|---|
| `tests/app/test_review_service.py` | 25 | CRUD + đồng bộ SQLite ⇄ Chroma ⇄ BM25 ⇄ cache, kể cả giả lập Chroma lỗi và COMMIT lỗi |
| `tests/integration/test_flows.py` | 21 | 5 luồng qua API (ảnh, tìm, so sánh, hỏi đáp, chat), ảnh lỗi, mã HTTP |
| `tests/app/test_scope_expansion.py` | 18 | Mở phạm vi trang sức/tất… thành phụ kiện; router không đẩy sang `gemini_ood` |
| `tests/app/test_grounded_qa.py` | 17 | Guard trích dẫn, ngắt mạch, chế độ trích xuất, đồng bộ với CRUD |
| `tests/app/test_agent.py` | 16 | IntentRouter nhiều tầng, ShopAgent: ảnh / ảnh + câu hỏi / chữ, bộ nhớ phiên, nhãn nguồn |
| `tests/app/test_product_query.py` | 14 | Phân tích câu tìm kiếm, lọc cứng loại/màu/giới tính, gợi ý cùng loại |
| `tests/app/test_store_layer.py` | 14 | Tầng dữ liệu trên dữ liệu tổng hợp |
| `tests/app/test_streamlit_pages.py` | 8 | Smoke test các trang Streamlit |
| `tests/integration/test_package.py` | 6 | Chỉ một client Gemini, module đúng vị trí `# repo:`, tài nguyên thành viên tồn tại |
| `tests/app/test_data_build_real.py` | 5 | Dữ liệu thật đã dựng (tự bỏ qua nếu chưa có) |
| `tests/app/test_summary.py` | 5 | Tóm tắt khách quan: thống kê bằng code, guard ý không nguồn, cache |
| `tests/app/test_extra_import.py` | 4 | Nhập ảnh bổ sung |
| `tests/app/test_phase5.py` | 3 | Cache embedding theo hash, encoder ONNX, chấm RAG bằng code |
| `tests/app/test_search_diversity.py` | 2 | Đa dạng hoá kết quả |
| `tests/integration/test_realdata.py` | 2 | Tích hợp trên dữ liệu thật (tự bỏ qua nếu thiếu) |
| `tests/app/test_grounded_live.py` | 1 | Gọi Gemini thật (marker `live`, bị loại khỏi lần chạy mặc định) |

Ngoài ra, 5 thư mục thành viên có test riêng, tổng **177 hàm test** (chưa tính tham số hoá): Trung 35, Tuấn Đạt 27, Chiến 40, Khoa 26, Hoàng 49. Đếm bằng AST trên `*/tests/test_*.py`.

## 3. Kết quả chạy lại khi lập tài liệu (03/12/2026)

Để không đụng dữ liệu thật, bộ test ở gốc dự án được chạy trên **bản sao mã nguồn** trong môi trường Linux tách biệt, Gemini giả lập (`MSA_LLM_MOCK=1`), không tải model (`HF_HUB_OFFLINE=1`):

```
150 passed, 10 skipped, 1 deselected in 9.55s
```

| Kết quả | Số | Giải thích |
|---|---|---|
| Passed | 150 | – |
| Skipped | 10 | Cần dữ liệu thật/ONNX không có trong bản sao: 5 ở `test_data_build_real.py` ("chưa dựng SQLite"), 1 `test_extra_import.py`, 1 `test_grounded_qa.py`, 1 `test_phase5.py` ("chưa xuất ONNX"), 2 `test_realdata.py` ("chưa có shared_data") |
| Deselected | 1 | Test `live` gọi Gemini thật |
| Failed | 0 | – |

Khác biệt môi trường so với máy Windows: Python 3.13.18 (máy dự án 3.11.9), numpy 2.5.3 (máy dự án 2.4.6); chromadb 1.5.9, streamlit 1.67.0, scikit-learn 1.9.1 trùng phiên bản ghim. Vì vậy kết quả trên chứng minh **logic** đúng, chưa chứng minh trên đúng môi trường Windows.

**Test của 5 thư mục thành viên chưa được chạy lại** trong lần lập tài liệu này. Kết quả gần nhất theo `CLAUDE.md` (12/11/2026, máy Windows): tích hợp 29 passed; Trung 53 passed + 1 skipped; Tuấn Đạt 24 + 3 skipped; Chiến 52; Khoa 32; Hoàng 78. Trạng thái hiện tại của các test này: **CHUA XAC MINH**.

Lệnh chạy trên máy dự án:
```bat
.venv\Scripts\python.exe -m pytest -q
for %d in (01_Trung 02_TuanDat 03_Chien 04_Khoa 05_Hoang) do (cd %d && ..\.venv\Scripts\python.exe -m pytest -q & cd ..)
```

## 4. Đánh giá chất lượng mô hình (không phải unit test)

| Đánh giá | Bộ dữ liệu | Kết quả chính | Loại số liệu | File |
|---|---|---|---|---|
| Retrieval review | 209 câu của `03_Chien/eval/eval_qa.jsonl` | Hit@5 0,914; MRR@10 0,664 | [Thật–tổng hợp] | `results/rag/retrieval_runtime.json` |
| RAG đầu-cuối | 235 câu trong phạm vi | Từ chối đúng 0,967; từ chối nhầm 0,006; trích dẫn hợp lệ 1,000 | [Thật–tổng hợp] | `results/rag/rag_eval_summary.json` |
| RAG chấm bởi LLM | 50 câu | faithfulness 0,992; relevance 1,96/2 | [LLM chấm] | `results/rag/rag_llm_judge.json` |
| Router | tuning 78 / held-out 49 câu | 0,910 / 0,918 (có Gemini) | [Thật–tổng hợp] | `results/agent/router_eval.md` |
| Cổng ảnh + câu hỏi | ảnh biến đổi + ảnh Shopee | precision gắn SP 0,941 | [Thật–tổng hợp] | `results/agent/visual_gate.json` |
| Tìm chữ | 159 truy vấn sinh từ mẫu câu | P@10 0,791 (SQLite) | [Thật–tổng hợp] | `results/search/precision.md` |

Nhãn của `eval_qa` và `eval_router` **chưa có người thật duyệt**. File `results/rag/human_rating_50.csv` chờ 2 người chấm; độ đồng thuận người–LLM: **CHƯA ĐO** (`results/TONG_HOP_KET_QUA_APP.md` mục 8).

## 5. Phạm vi chưa được kiểm thử

| Phạm vi | Lý do / bằng chứng |
|---|---|
| Gemini thật ở quy mô lớn (30 lượt/luồng) | Quota 20 lời/ngày/model |
| Ảnh khách chụp ngoài đời | Chưa có bộ ảnh; τ_v, δ mới hiệu chỉnh trên ảnh tổng hợp |
| Giao diện trên trình duyệt thật (click, nhiều người dùng cùng lúc) | Chỉ có AppTest smoke test |
| Chế độ LAN và ghi đồng thời từ nhiều máy | Không có test |
| File `.bat` trên Windows | Không có test tự động |
| Khôi phục sau mất điện giữa lúc ghi SQLite và Chroma | Chỉ giả lập lỗi trong test, chưa thử tắt tiến trình thật |
| FastAPI với index và catalog thật | `test_realdata.py` tự bỏ qua khi thiếu dữ liệu |
| Hồi quy hiệu năng | Script đo có trong `eval/`, nhưng không chạy tự động |

---
[← 10 Bảo mật & hiệu năng](10_BAO_MAT_VA_HIEU_NANG.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [12 – Kiểm toán kỹ thuật](12_KIEM_TOAN_KY_THUAT.md)
