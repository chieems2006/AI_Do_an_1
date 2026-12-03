# 01 – Tổng quan dự án

[← Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [02 – Phân tích nghiệp vụ](02_PHAN_TICH_NGHIEP_VU.md)

## 1. Tóm tắt một đoạn

MSA (Multimodal Shopping Assistant) là một **trợ lý mua sắm thời trang** chạy trên máy cá nhân. Hệ thống có 4 năng lực chính:

1. **Tìm sản phẩm bằng ảnh**: khách gửi ảnh, hệ thống trả về các món giống nhất trong kho.
2. **Hỏi đáp về sản phẩm bằng tiếng Việt**: câu trả lời chỉ dựa trên review của khách, có trích mã review.
3. **Tìm kiếm bằng chữ và so sánh 2–3 sản phẩm.**
4. **Trò chuyện**: câu ngoài phạm vi được chuyển sang Gemini, có gắn nhãn nguồn.

Ngoài ra, nhóm có thể thêm/sửa/xoá review ngay trên giao diện. Thay đổi được đồng bộ tức thì vào kho tìm kiếm để lần hỏi tiếp theo dùng được ngay.

Bằng chứng: `README.md` (mục "Cách chạy demo"), `CLAUDE.md` (mục "App Streamlit"), `src/msa/agent/shop_agent.py` (docstring đầu file).

## 2. Bối cảnh và ràng buộc

| Hạng mục | Giá trị | Nguồn |
|---|---|---|
| Loại dự án | Đồ án 1 môn học, nhóm 5 người (Trung, Tuấn Đạt, Chiến, Khoa, Hoàng) | `CLAUDE.md`, `README.md` |
| Thời gian kế hoạch | 05/11 – 25/11/2026 (3 tuần); app Streamlit bổ sung từ 30/11/2026, mở phạm vi 01/12/2026 | `CLAUDE.md`, `git log` |
| Ngân sách | 0 đồng: dùng dataset công khai, Gemini free tier, model mã nguồn mở | `CLAUDE.md` (Quy ước) |
| Phần cứng mục tiêu | 2 CPU, 7 GB RAM, không GPU | `requirements.txt` dòng 1–3; `results/TONG_HOP_KET_QUA_APP.md` |
| Máy phát triển thực tế | Windows, 16 CPU, RTX 4060 Laptop; mọi phép đo hiệu năng ghim 2 lõi để giả lập máy đích | `CLAUDE.md` (Môi trường); `results/TONG_HOP_KET_QUA_APP.md` |

## 3. Đối tượng sử dụng

| Đối tượng | Họ dùng gì | Ghi chú |
|---|---|---|
| **Khách mua sắm** (giả lập) | Trang *Cửa hàng*, *Trợ lý*, *Chi tiết* để xem, hỏi, tìm, so sánh | Không có tài khoản/đăng nhập |
| **Thành viên nhóm** (quản trị dữ liệu) | Thêm/sửa/xoá review, kiểm tra đồng bộ, đồng bộ lại toàn bộ | Cùng giao diện, **không phân quyền** (xem [10](10_BAO_MAT_VA_HIEU_NANG.md)) |
| **Giảng viên / hội đồng** | Xem demo, đọc báo cáo số liệu | `BAO_CAO_TONG_HOP.md`, `results/TONG_HOP_KET_QUA_APP.md` |

## 4. Sản phẩm hiện có

Dự án có **hai giao diện** chạy song song. Đây là điểm dễ gây nhầm, nên cần nhớ:

| Giao diện | Công nghệ | Cổng | Lấy dữ liệu từ | Cách chạy | Trạng thái |
|---|---|---|---|---|---|
| **App chính (mới)** | Streamlit, 5 trang | 8501 | SQLite `data/msa.sqlite` + Chroma + FAISS hợp nhất (5.078 SP) | `CHAY_WEB.bat` | **Đã hoàn thành** (giai đoạn 1–5 theo `CLAUDE.md`) |
| **Demo cũ** | Gradio (`02_TuanDat/app/app.py`) gọi API FastAPI | 7860 (UI), 8000 (API) | Catalog parquet 4.593 SP FPI (`shared_data`), **không** dùng SQLite | `CHAY_DU_AN.bat` | Đã hoàn thành ở mức demo; không có CRUD review |

Bằng chứng: `CHAY_WEB.bat` (chạy `streamlit run app\main.py`), `CHAY_DU_AN.bat` + `scripts/chay_du_an.py` (`run_api`, `run_ui` chạy `02_TuanDat/app/app.py`), `results/TONG_HOP_KET_QUA_APP.md` mục 4e ("catalog của API `/chat` (UI Gradio) chỉ có 4.593 SP FPI").

## 5. Dữ liệu đang có (đếm trực tiếp trên bản sao `data/msa.sqlite`, 03/12/2026)

| Bảng / nhóm | Số lượng |
|---|---|
| Sản phẩm (`products`) | **5.078** = FPI 4.650 (4.385 sau làm sạch + 265 nhập bổ sung) + ViMRHP/Shopee 428 |
| Theo nhóm | quần áo 2.350 · giày dép 1.659 · phụ kiện 765 · mũ 290 · ngoài phạm vi 14 |
| Review (`reviews`) | **9.317**, tất cả nguồn ViMRHP; 0 review do người dùng thêm; 0 review đã xoá |
| SP có review | 428 (toàn bộ SP Shopee); SP FPI chưa có review nào |
| Bộ sưu tập trang Cửa hàng (`collections`) | 400 SP (`dataset_quan_ao_mu_giay`) |

> Lưu ý quan trọng về nghiệp vụ: ảnh FPI (4.650 SP) và review tiếng Việt (428 SP Shopee) là **hai nguồn khác nhau**. Hỏi đáp về chất lượng chỉ trả lời được cho 428 SP Shopee, hoặc cho SP FPI sau khi nhóm tự thêm review (xem [02](02_PHAN_TICH_NGHIEP_VU.md) mục 4).

## 6. Trạng thái tổng thể

| Thành phần | Trạng thái | Bằng chứng chính |
|---|---|---|
| Dữ liệu hợp nhất SQLite + Chroma + FAISS | **Đã hoàn thành** | `scripts/build_*.py`, `results/data/*.json` |
| CRUD review đồng bộ tức thì | **Đã hoàn thành** | `src/msa/store/review_service.py`, 14 test `tests/app/test_review_service.py` |
| Hỏi đáp RAG có trích dẫn + guard | **Đã hoàn thành**; chất lượng mới được LLM chấm, **chưa có người chấm** | `src/msa/rag/grounded.py`, `results/rag/*` |
| Agent/Router 3 module | **Đã hoàn thành**; độ chính xác held-out 0,918 (có Gemini) | `src/msa/agent/shop_agent.py`, `results/agent/router_eval.md` |
| Tìm bằng ảnh | **Đã hoàn thành**; mới đo trên ảnh biến đổi tổng hợp, **chưa có ảnh chụp ngoài đời** | `src/msa/search/visual.py`, `results/agent/visual_gate.json` |
| Tìm kiếm chữ + so sánh | **Đã hoàn thành** | `src/msa/api/product_query.py`, `src/msa/api/compare.py` |
| Tóm tắt ưu/nhược điểm từ review | **Đang hoàn thiện** (mới gọi thật 1 lần; chất lượng CHƯA ĐO) | `results/TONG_HOP_KET_QUA_APP.md` mục 4d |
| Đăng nhập / phân quyền | **Chưa triển khai** | Không có code auth trong `src/`, `app/` |
| Triển khai server / Docker / CI | **Chưa triển khai** | Không có Dockerfile, không có thư mục CI |
| Các quyết định nhóm A–F, G1–G7 | **Chỉ có thiết kế/đề xuất**, chưa ký | `00_Chung/QUYET_DINH_CAN_CHOT.md` |

Một lưu ý về quản lý mã nguồn: thay đổi từ ngày 01/12 (trang Cửa hàng, tìm chính xác, mở phạm vi…) **chưa được commit**. `git status` ghi nhận 23 file sửa và 17 file mới. Xem [12](12_KIEM_TOAN_KY_THUAT.md) mục 4.

## 7. Kết quả đo nổi bật (đều có file nguồn)

| Chỉ số | Giá trị | Loại số liệu | File |
|---|---|---|---|
| RAG – từ chối đúng khi không có thông tin | 0,967 (58/60) | [Thật–tổng hợp] | `results/rag/rag_eval_summary.json` |
| RAG – trích dẫn hợp lệ sau guard | 1,000 (176/176) | [Thật–tổng hợp] | như trên |
| RAG – faithfulness | 0,992 | [LLM chấm] | `results/rag/rag_llm_judge.json` |
| Router – held-out 49 câu | 0,918 | [Thật–tổng hợp] | `results/agent/router_eval.md` |
| Tìm chữ – P@10 | 0,490 → 0,791 | [Thật–tổng hợp] | `results/search/precision.md` |
| CRUD thêm review p95 | 67 ms | [Thật–thật] | `results/crud/bench_crud.json` |
| RAM server Streamlit | 1.819 MB | [Thật–thật] | `results/latency/app_ram.json` |

---
[← Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [02 – Phân tích nghiệp vụ](02_PHAN_TICH_NGHIEP_VU.md)
