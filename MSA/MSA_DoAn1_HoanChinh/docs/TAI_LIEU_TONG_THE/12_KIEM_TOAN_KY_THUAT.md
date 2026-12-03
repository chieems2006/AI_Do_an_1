# 12 – Kiểm toán kỹ thuật

[← 11 Kiểm thử](11_KIEM_THU_VA_CHAT_LUONG.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [13 – Lộ trình](13_LO_TRINH_PHAT_TRIEN.md)

## 1. Kết luận nhanh

Phần lõi kỹ thuật **tốt so với một đồ án 3 tuần**: kiến trúc rõ, đồng bộ dữ liệu có xử lý lỗi, câu trả lời AI có cơ chế chống bịa bằng code, mọi con số có file nguồn, 150 test tự động chạy lại đều pass.
Các điểm yếu lớn **không nằm ở thuật toán** mà ở vận hành:
- Mã nguồn mới chưa commit.
- Không có đăng nhập.
- Hai giao diện dùng hai catalog khác nhau.
- Đánh giá chất lượng mới dựa trên dữ liệu tổng hợp và LLM chấm.

## 2. Rủi ro ưu tiên cao

| # | Rủi ro | Bằng chứng | Hậu quả | Mức |
|---|---|---|---|---|
| R1 | **Thay đổi từ 01/12 chưa được commit**: 23 file sửa + 17 file/thư mục mới. Trong số file mới có code app đang dùng: `src/msa/api/product_query.py`, `app/views/shop.py`, `src/msa/store/scope.py`, `scripts/expand_scope.py`, `scripts/tag_collection.py`, `CHAY_WEB.bat` | `git status` (03/12/2026); commit cuối `bf35ba9` ngày 30/11 | Hỏng ổ hoặc lỡ thao tác git là mất trang Cửa hàng, tìm chính xác, mở phạm vi. Bản trong git chỉ là phiên bản ngày 30/11, thiếu các tính năng trên | **Rất cao** |
| R2 | Không có đăng nhập/phân quyền; chế độ LAN cho phép ai trong mạng cũng xoá review hoặc đồng bộ lại toàn bộ | `CHAY_WEB.bat`, `app/views/admin.py` | Mất/sai dữ liệu khi demo trước lớp | Cao (khi mở LAN) |
| R3 | Dữ liệu chỉ nằm trên 1 máy, `data/` không commit, không có backup tự động | `.gitignore`, `data/backup/` (sao tay) | Mất review người dùng, phải dựng lại vài giờ | Cao |
| R4 | `build_catalog.py --force` xoá DB, mất review người dùng | `scripts/build_catalog.py` | Thao tác nhầm không hoàn tác được | Trung bình |
| R5 | Chất lượng chưa có người thật kiểm: nhãn eval, chấm RAG, ảnh ngoài đời | `results/TONG_HOP_KET_QUA_APP.md` mục 8 | Số liệu báo cáo có thể lạc quan | Trung bình (về học thuật) |
| R6 | Gemini free tier 20 lời/ngày/model | `CLAUDE.md` | Demo đông người làm cạn quota → chuyển chế độ trích xuất | Trung bình (đã có phương án dự phòng) |

## 3. Điểm mạnh (có bằng chứng)

| Điểm mạnh | Bằng chứng |
|---|---|
| Đồng bộ SQLite ⇄ Chroma ⇄ BM25 ⇄ cache trong một luồng xử lý có rollback và bù trừ; có công cụ kiểm/sửa lệch | `src/msa/store/review_service.py`; 25 test |
| Chống "bịa" bằng code: guard bỏ câu không trích dẫn hợp lệ; trích dẫn hợp lệ sau guard 176/176 | `src/msa/rag/grounded.py`; `results/rag/rag_eval_summary.json` |
| Dự phòng khi Gemini lỗi: ngắt mạch + chế độ trích nguyên văn, hệ thống không "chết" | `CircuitBreaker`, `extractive_answer` |
| Router tiết kiệm: luật → LR → Gemini, chỉ 16,3% tin gọi Gemini | `results/agent/router_eval.md` |
| Kỷ luật số liệu: mỗi bảng có nhãn loại số liệu, file nguồn và lệnh tái lập; phân biệt tuning/held-out | `00_Chung/THUAT_NGU.md`, `results/` |
| Một cổng Gemini duy nhất, có test kiểm | `tests/integration/test_package.py` |
| Đường dẫn tập trung một chỗ, DB lưu đường dẫn ảnh tương đối | `src/msa/paths.py` |
| Bí mật được bảo vệ: header thay vì URL, che key trong log, `.env` bị ignore | `src/msa/llm_gateway.py`, `.gitignore` |
| Tối ưu có đo trước/sau và dám **không áp dụng** khi kết quả xấu (ONNX int8) | `results/opt/optimizations.md` |

## 4. Điểm yếu và nợ kỹ thuật

| # | Vấn đề | Bằng chứng | Ảnh hưởng | Đề xuất |
|---|---|---|---|---|
| D1 | Hai hệ thống song song (Streamlit + SQLite và FastAPI/Gradio + parquet), cùng câu hỏi ra kết quả khác nhau | [03](03_KIEN_TRUC_HE_THONG.md) mục 4; `results/TONG_HOP_KET_QUA_APP.md` mục 4e | Khó bảo trì, dễ nhầm khi demo | Chọn Streamlit làm chính; cho API đọc từ SQLite hoặc đánh dấu "legacy" |
| D2 | Mặc định `MSA_SHARED_DATA = /home/claude/work/shared_data` (đường dẫn môi trường cloud cũ) | `src/msa/paths.py` dòng 68 | Quên đặt `.env` thì lỗi khó hiểu | Đổi mặc định sang thư mục trong dự án, hoặc báo lỗi rõ |
| D3 | Không có migration: thêm cột vào `SCHEMA` không tự áp vào DB cũ | `src/msa/store/db.py` (`CREATE TABLE IF NOT EXISTS`) | Nâng cấp phải dựng lại (mất review) hoặc sửa tay | Script migration theo `meta.schema_version` |
| D4 | Tài liệu lệch phiên bản: `README.md` ghi Python 3.13, `.venv` là 3.11.9; README mục 2 còn ghi kết quả test ngày 05/11 | `README.md`, `CLAUDE.md` | Người mới cài sai | Cập nhật README |
| D5 | Hai file requirements (gốc và `05_Hoang/repo_skeleton`); `CHAY_DU_AN.bat` hướng dẫn cài file thứ hai; gradio chỉ có ở file thứ hai | `CHAY_DU_AN.bat`, `requirements.txt` | Cài thiếu thư viện | Gộp một file hoặc ghi rõ |
| D6 | Catalog của Agent chụp lúc khởi động; SP mới cần khởi động lại app | `shop_agent.build_agent` | Nhập SP xong tìm không thấy | Thêm hook làm mới catalog |
| D7 | Không có nút khôi phục review đã xoá mềm | `review_service.py` | Xoá nhầm phải sửa DB | Thêm `restore_review` + nút trên trang Quản trị |
| D8 | Chưa có backup tự động, CI, đo coverage | – | Rủi ro hồi quy, mất dữ liệu | Script backup + GitHub Actions chạy pytest |
| D9 | Luật router là nhiều regex tiếng Việt viết tay, đã từng lỗi (`o to` khớp "có tốt", `tat` khớp "tất cả") | docstring `src/msa/agent/router.py` | Khó bảo trì, dễ hồi quy | Giữ bộ test router, bổ sung câu khi có lỗi |
| D10 | Dữ liệu: ảnh FPI 60×80; SP FPI không có giá/size/mô tả; giới tính SP Shopee có thể sai (thắt lưng nam mang `Women`) | [06](06_TAI_LIEU_CO_SO_DU_LIEU.md) mục 7 | Giới hạn chất lượng tìm kiếm và lọc | Bổ sung dữ liệu, kiểm tay nhãn |
| D11 | Hiển thị Markdown của nội dung người dùng (review, tin nhắn) | `app/views/chat.py`, `product_detail.py` | Có thể chèn link/định dạng lạ | Hiển thị dạng văn bản thô hoặc lọc |
| D12 | `QUYET_DINH_CAN_CHOT.md` (A–F, G1–G7) chưa ký | `00_Chung/QUYET_DINH_CAN_CHOT.md` | Một số lựa chọn (model ảnh, τ_v) chưa chính thức | Họp chốt |

## 5. Lịch sử git

| Hạng mục | Giá trị |
|---|---|
| Số commit | 14 (12/11 → 30/11/2026) |
| Commit cuối | `bf35ba9` 30/11/2026 "Import 265 extra FPI products from a local image folder" |
| Thay đổi chưa commit | 23 file sửa (M), 17 mục mới (??), gồm code, test, kết quả đo ngày 01/12 |
| Gốc kho git | `D:\Do_an_1` (dự án nằm trong `MSA/MSA_DoAn1_HoanChinh`) |

## 6. Hiệu năng, mở rộng, thương mại hoá

| Khía cạnh | Đánh giá |
|---|---|
| Hiệu năng | Đạt mục tiêu máy 2 CPU: thao tác cục bộ < 330 ms p95; Gemini thêm khoảng 1 s; RAM 1,8 GB (< 4 GB) – [10](10_BAO_MAT_VA_HIEU_NANG.md) |
| Mở rộng | Hợp cho 1 máy, vài người dùng, vài nghìn SP. Muốn nhiều người dùng cần tách backend API dùng chung SQLite/Postgres, hàng đợi ghi, index ANN |
| Thương mại hoá | **Chưa sẵn sàng**: (1) ViMRHP CC BY-NC-ND **cấm dùng thương mại**; license Fashion Product Images CHUA XAC MINH; (2) Gemini free tier; (3) không có xác thực/thanh toán/giá/tồn kho; (4) dữ liệu sản phẩm không phải của doanh nghiệp thật |

## 7. Ma trận rủi ro tổng hợp

```mermaid
quadrantChart
    title Rủi ro: khả năng xảy ra × mức ảnh hưởng
    x-axis Khả năng thấp --> Khả năng cao
    y-axis Ảnh hưởng thấp --> Ảnh hưởng cao
    quadrant-1 Xử lý ngay
    quadrant-2 Theo dõi
    quadrant-3 Chấp nhận
    quadrant-4 Giảm thiểu
    R1 code chưa commit: [0.7, 0.9]
    R2 không đăng nhập: [0.5, 0.7]
    R3 không backup: [0.4, 0.85]
    R4 build --force: [0.2, 0.7]
    R5 số liệu chưa người duyệt: [0.8, 0.5]
    R6 quota Gemini: [0.8, 0.35]
```

Vị trí trên sơ đồ là **ước lượng định tính** của người lập tài liệu, không phải số đo.

---
[← 11 Kiểm thử](11_KIEM_THU_VA_CHAT_LUONG.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [13 – Lộ trình](13_LO_TRINH_PHAT_TRIEN.md)
