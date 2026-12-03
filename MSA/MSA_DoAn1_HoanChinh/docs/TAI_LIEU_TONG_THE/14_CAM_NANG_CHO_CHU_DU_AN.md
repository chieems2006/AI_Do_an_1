# 14 – Cẩm nang cho chủ dự án

[← 13 Lộ trình](13_LO_TRINH_PHAT_TRIEN.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [15 – Thuật ngữ](15_BANG_THUAT_NGU_ANH_VIET.md)

Cẩm nang này dành cho người **không chuyên lập trình** nhưng chịu trách nhiệm dự án. Các việc cần sửa code đều kèm sẵn câu lệnh hoặc mẫu yêu cầu để giao cho lập trình viên/Claude Code.

## 1. Việc hằng ngày (5 phút)

| Việc | Cách làm |
|---|---|
| Chạy demo | Bấm đúp `CHAY_WEB.bat` → mở http://localhost:8501. Khi trình bày trước nhiều người, nên dùng `CHAY_WEB.bat mock` để không tốn quota Gemini |
| Kiểm dữ liệu còn khớp | Trang **Quản trị dữ liệu** → bấm kiểm tra. Kết quả phải "khớp" (số review active = số vector) |
| Xem trợ lý đã trả lời gì | Mở `logs/requests.jsonl` bằng Notepad: mỗi dòng là một lượt, có `route`, `label`, `latency_ms` |
| Xem đã tốn bao nhiêu lời gọi Gemini | `runtime/logs/llm_calls.jsonl` – đếm số dòng có ngày hôm nay; giới hạn 20/ngày/model |
| Xem ai đã sửa/xoá review | `runtime/logs/review_ops.jsonl` – ghi thao tác, review_id, thời gian. **Không ghi ai làm**, vì hệ thống không có tài khoản |

## 2. Quản lý mã nguồn (quan trọng nhất)

Hiện có 40 mục thay đổi chưa commit ([12](12_KIEM_TOAN_KY_THUAT.md) R1). Thói quen đề xuất: **sau mỗi buổi làm việc**, chạy trong thư mục `D:\Do_an_1`:

```bat
git status
git add MSA/MSA_DoAn1_HoanChinh
git commit -m "Mô tả ngắn việc đã làm"
```

`.gitignore` đã chặn `.env`, `data/`, `runtime/`, `logs/` nên không lo lộ key hay đẩy file nặng. Trước khi commit vẫn nên kiểm: `git status` không được có dòng `.env`.

## 3. Giám sát chất lượng

| Muốn biết | Xem ở đâu | Ngưỡng tham khảo |
|---|---|---|
| Hệ thống có trả lời đúng nguồn không | `results/rag/rag_eval_summary.json` | trích dẫn hợp lệ 1,000; từ chối đúng ≥ 0,9 |
| Trợ lý có hiểu ý khách không | `results/agent/router_eval.md` | held-out ≥ 0,9 |
| Có chậm không | `results/latency/latency_final.json` | p95 luồng ảnh < 1 s không tính Gemini |
| Số liệu báo cáo có khớp file không | `python 00_Chung/kiem_dinh/check_numbers.py --strict` | 100% khớp |
| Test còn pass không | `.venv\Scripts\python.exe -m pytest -q` | 0 failed |

## 4. Sửa lỗi – quy trình chuẩn

```mermaid
flowchart TD
    A[Phát hiện lỗi khi dùng] --> B[Ghi lại: trang nào, đã nhập gì, ảnh chụp màn hình, giờ]
    B --> C[Tìm dòng tương ứng trong logs/requests.jsonl theo giờ]
    C --> D{Loại lỗi}
    D -- Trả lời sai ý --> E[Lỗi router → thêm câu vào bộ test router]
    D -- Trả lời sai nội dung --> F[Kiểm review được trích: có đúng SP? guard có cắt?]
    D -- Báo lỗi hệ thống --> G[Xem trường error trong log]
    E & F & G --> H[Giao việc kèm log + câu tái hiện]
    H --> I[Lập trình viên sửa + thêm test]
    I --> J[Chạy pytest -q: 0 failed]
    J --> K[Commit]
```

Mẫu yêu cầu giao cho Claude Code:
> "Đọc `CLAUDE.md` và `docs/TAI_LIEU_TONG_THE/05_HUONG_DAN_DOC_MA_NGUON.md`. Lỗi: khi gõ '<câu>' ở trang Trợ lý, hệ thống trả '<kết quả>' (log: <dán dòng JSON>). Kỳ vọng: '<kết quả đúng>'. Hãy tìm nguyên nhân, sửa, thêm test tái hiện vào `tests/app/`, chạy `pytest -q`. Không sửa file eval gốc, không chạy `build_catalog.py --force`."

## 5. Thêm tính năng / thay đổi giao diện / thay đổi CSDL

| Muốn | File liên quan | Lưu ý |
|---|---|---|
| Đổi chữ, bố cục trang | `app/views/<trang>.py`, `app/ui_common.py` | Kiểm lại bằng `tests/app/test_streamlit_pages.py` |
| Thêm trang mới | Tạo `app/views/<ten>.py`, khai báo trong danh sách `pages` ở `app/main.py` | – |
| Thêm loại câu hỏi cho trợ lý | `src/msa/agent/router.py` (luật), `01_Trung/eval/eval_router_seed.jsonl` (mẫu cho LR) | Đo lại bằng `eval/eval_router.py` |
| Đổi cách trả lời về SP | `03_Chien/prompts/rag_grounded_v2.md` | Prompt có phiên bản; đo lại bằng `eval/eval_rag.py rescore` (không tốn quota) |
| **Thêm cột vào CSDL** | `src/msa/store/db.py` | Không có migration ([06](06_TAI_LIEU_CO_SO_DU_LIEU.md) mục 6). An toàn nhất: **(1)** sao lưu `data/`; **(2)** viết script `ALTER TABLE … ADD COLUMN` riêng chạy trên DB đang có; **(3)** thêm cột vào `SCHEMA` để DB mới cũng có. **Không** dùng `build_catalog.py --force` |
| Thêm sản phẩm từ thư mục ảnh | `scripts/import_extra_images.py --src <thư mục>` → `scripts/build_unified_index.py --model dinov2_s --reuse-from data/indexes/unified_dinov2_s` → **khởi động lại app** | Agent chỉ thấy SP mới sau khi khởi động lại |
| Đổi model Gemini | Sửa `GEMINI_MODEL` trong `.env` | Đo lại RAG trước khi dùng chính thức |
| Đổi model embedding review | `MSA_REVIEW_EMBEDDER` + `scripts/build_review_vectors.py --model <key>` | Tạo collection mới, không trộn vector cũ |

## 6. Cập nhật phiên bản thư viện

1. Sao lưu `.venv` (hoặc ghi lại `pip freeze > pip_freeze_cu.txt`).
2. Sửa phiên bản trong `requirements.txt` **từng thư viện một**.
3. `pip install -r requirements.txt` → `pytest -q` → chạy thử `CHAY_WEB.bat mock`.
4. Đặc biệt cẩn thận với `chromadb` (định dạng lưu trữ có thể đổi), `torch`/`transformers` (vector đổi thì phải dựng lại index), `numpy` (2.5.x cần Python ≥ 3.12 theo `CLAUDE.md`).

## 7. Danh sách kiểm tra trước buổi bảo vệ

- [ ] Đã commit mọi thay đổi (`git status` sạch, trừ file bị ignore)
- [ ] Đã sao lưu `data/` ra ổ khác
- [ ] `pytest -q` 0 failed trên máy demo
- [ ] `scripts\check_consistency.py` exit 0
- [ ] Chạy thử `CHAY_WEB.bat mock` và `CHAY_WEB.bat`: đủ 5 trang
- [ ] Quota Gemini hôm nay còn (đếm `llm_calls.jsonl`)
- [ ] Không mở chế độ `lan` trừ khi cần, vì không có đăng nhập
- [ ] Chuẩn bị câu trả lời cho các hạn chế: ảnh 60×80, chưa có ảnh ngoài đời, số liệu do LLM chấm

---
[← 13 Lộ trình](13_LO_TRINH_PHAT_TRIEN.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [15 – Thuật ngữ](15_BANG_THUAT_NGU_ANH_VIET.md)
