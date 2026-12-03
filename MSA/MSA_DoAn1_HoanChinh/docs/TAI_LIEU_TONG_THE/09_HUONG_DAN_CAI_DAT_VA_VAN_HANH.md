# 09 – Hướng dẫn cài đặt và vận hành

[← 08 API](08_TAI_LIEU_API.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [10 – Bảo mật & hiệu năng](10_BAO_MAT_VA_HIEU_NANG.md)

Tất cả lệnh chạy ở **gốc dự án** `D:\Do_an_1\MSA\MSA_DoAn1_HoanChinh`. Nguồn: `README.md` (mục "Cách chạy demo"), `CLAUDE.md`, `CHAY_WEB.bat`, `CHAY_DU_AN.bat`, `scripts/chay_du_an.py`.

## 1. Yêu cầu

| Hạng mục | Tối thiểu |
|---|---|
| Hệ điều hành | Windows (dùng file `.bat`); Linux/macOS chạy bằng lệnh Python tương đương |
| Python | 3.11 (`.venv` hiện tại là 3.11.9) |
| RAM / CPU | Server Streamlit dùng khoảng 1,8 GB RAM sau khi nạp model (`results/latency/app_ram.json`); mục tiêu thiết kế 2 CPU / 7 GB |
| Ổ đĩa | Thư mục `data/` hiện khoảng 320 MB (backup 26 MB, cache 41 MB, chroma 33 MB, eval 60 MB, images 32 MB, indexes 16 MB, models 108 MB, SQLite 5,5 MB) |
| Mạng | Chỉ cần khi gọi Gemini, tải model/dataset lần đầu, tải ảnh Shopee |

## 2. Cài đặt lần đầu

```bat
:: 1) Tạo môi trường ảo
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
:: (máy không GPU) cài torch bản CPU theo dòng chú thích đầu requirements.txt:
.venv\Scripts\python.exe -m pip install torch==2.15.0 torchvision==0.29.2 --index-url https://download.pytorch.org/whl/cpu
```

2) Tạo file `.env` ở gốc dự án. File này **không được commit**; `.gitignore` đã chặn.

| Biến | Bắt buộc | Ý nghĩa |
|---|---|---|
| `GEMINI_API_KEY` | Có (trừ khi chạy chế độ `mock`) | Key Gemini |
| `GEMINI_MODEL` | Không | Mặc định trong app: `gemini-3.5-flash-lite` |
| `MSA_SHARED_DATA` | Có khi dựng dữ liệu | Thư mục `shared_data` (catalog FPI, ảnh FPI, ViMRHP) |
| `MSA_RAW_DIR` | Có khi dựng dữ liệu | Dữ liệu thô tải về |

Lưu ý về định dạng: `.env` hiện tại bọc giá trị trong `<...>`. Code đã tự bỏ cặp `<>` (`scripts/chay_du_an.py` `load_env`, `msa.paths.env_value`). **Không** chạy `source .env` trong bash, vì sẽ in key ra lỗi (`CLAUDE.md`).

3) Dựng dữ liệu (một lần, theo đúng thứ tự):

```bat
.venv\Scripts\python.exe 02_TuanDat\src\scripts\03_clean.py --out data\build
.venv\Scripts\python.exe scripts\download_vimrhp_images.py
.venv\Scripts\python.exe scripts\build_catalog.py
.venv\Scripts\python.exe scripts\import_extra_images.py --src <thư mục ảnh>   :: tuỳ chọn
.venv\Scripts\python.exe scripts\tag_collection.py                           :: trang Cửa hàng
.venv\Scripts\python.exe scripts\build_unified_index.py --model dinov2_s
.venv\Scripts\python.exe scripts\build_review_vectors.py --model e5_small   :: ~6 phút
.venv\Scripts\python.exe scripts\check_consistency.py                       :: phải exit 0
```

## 3. Chạy hệ thống

| Việc | Lệnh | Địa chỉ |
|---|---|---|
| App chính (chỉ máy này) | bấm đúp `CHAY_WEB.bat` | http://localhost:8501 |
| App chính cho mạng LAN | `CHAY_WEB.bat lan` | http://<IP máy>:8501 – **không có đăng nhập**, chỉ dùng trong mạng tin cậy |
| Không tốn quota Gemini | `CHAY_WEB.bat mock` (kết hợp được: `CHAY_WEB.bat lan mock`) | – |
| Demo cũ (API + Gradio) | `CHAY_DU_AN.bat` (thêm `mock` nếu cần) | UI http://127.0.0.1:7860, API http://127.0.0.1:8000/docs |
| Dừng demo cũ | `DUNG_DU_AN.bat` | – |
| Dừng app chính | Đóng cửa sổ dòng lệnh (Ctrl+C) | – |

`CHAY_WEB.bat` tự đặt `PYTHONUTF8=1` và `HF_HUB_OFFLINE=1` (không tải model từ mạng khi chạy), nên model phải có sẵn trong cache HuggingFace từ lần dựng dữ liệu.

## 4. Toàn bộ biến môi trường (đọc từ code)

| Nhóm | Biến | Mặc định | Đọc ở |
|---|---|---|---|
| Gemini | `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_TIMEOUT` (30), `GEMINI_MAX_RETRIES` (app: 1, gateway: 3), `GEMINI_RPM` (4), `GEMINI_THINKING_BUDGET`, `GEMINI_THINKING_LEVEL` | – | `src/msa/llm_gateway.py`, `app/resources.py` |
| Chế độ | `MSA_LLM_MOCK` (=1 giả lập Gemini), `MSA_LOCAL_LLM` (bật Ollama), `MSA_VISUAL_ENCODER` (`torch` / `onnx_fp32` / `onnx_int8`), `MSA_REVIEW_EMBEDDER` (`e5_small`), `MSA_VISUAL_MODEL` | – | `app/resources.py`, `src/msa/store/review_vectors.py` |
| Đường dẫn dữ liệu | `MSA_DATA_DIR` (`data/`), `MSA_DB_PATH` (`data/msa.sqlite`), `MSA_CHROMA_DIR` (`data/chroma`), `MSA_UNIFIED_INDEX`, `MSA_VIMRHP_IMAGES`, `MSA_EXTRA_IMAGES`, `MSA_CLEAN_CATALOG`, `MSA_FPI_RAW`, `MSA_EXTRA_SRC`, `MSA_SHARED_DATA`, `MSA_RAW_DIR` | xem `src/msa/paths.py` | `src/msa/paths.py` |
| Runtime | `MSA_RUNTIME_DIR` (`runtime/`), `MSA_RESULTS_DIR` (`results/`), `MSA_REQUEST_LOG` (`logs/requests.jsonl`), `MSA_ENV_FILE` | – | `paths.py`, `app/resources.py` |
| API cũ | `MSA_CATALOG`, `MSA_IMAGES_ROOT`, `MSA_VISUAL_INDEX`, `MSA_VISUAL_BACKEND`, `MSA_QA_BACKEND`, `MSA_RAG_DENSE`, `MSA_LOG_DIR`, `MSA_CACHE_DIR`, `MSA_TAU_V`, `MSA_TAU_R`, `MSA_API_PORT` (8000), `MSA_UI_PORT` (7860) | – | `src/msa/api/main.py`, `scripts/chay_du_an.py` |
| Khác | `MSA_TORCH_THREADS`, `MSA_PRELOAD`, `MSA_PRECISION`, `MSA_ONNX_DIR`, `MSA_KB_PATH`, `MSA_RAG_CACHE_DIR`, `MSA_LLM_CACHE_PATH`, `MSA_NO_PAUSE`, `HF_HUB_OFFLINE` | – | nhiều file |

Đáng chú ý: giá trị mặc định của `MSA_SHARED_DATA` trong `src/msa/paths.py` là `/home/claude/work/shared_data`, một đường dẫn của môi trường cloud cũ, **không tồn tại trên Windows**. Vì vậy biến này **phải** được đặt trong `.env` (xem [12](12_KIEM_TOAN_KY_THUAT.md)).

## 5. Build và deploy

| Hạng mục | Thực tế |
|---|---|
| Build | Không có bước build/đóng gói; chạy thẳng mã Python |
| Deploy | Chỉ chạy cục bộ trên máy Windows; chế độ LAN là cách "chia sẻ" duy nhất |
| Docker / CI/CD / server | **Chưa triển khai** |
| Cấu hình Streamlit | `.streamlit/config.toml`: `address = "localhost"`, `port = 8501`, `headless = true`, tắt `gatherUsageStats` |

## 6. Sao lưu và khôi phục

Dự án **không có công cụ backup tự động**. Thư mục `data/backup/` hiện có 2 bản SQLite (trước nhập ảnh bổ sung, trước mở phạm vi) và 1 bản index. Không tìm thấy code tạo các bản này, nên khả năng cao là sao chép tay.

**Quy trình sao lưu đề xuất** (dựa trên cấu trúc dữ liệu thực tế; *chưa có script tương ứng trong dự án*):
1. Dừng app (đóng cửa sổ Streamlit) để SQLite ghi hết WAL.
2. Sao chép **cùng lúc** `data/msa.sqlite` (và `-wal`, `-shm` nếu còn), thư mục `data/chroma/`, thư mục `data/indexes/`. SQLite và Chroma phải cùng thời điểm, nếu không hai kho sẽ lệch.
3. Ghi kèm ngày giờ vào tên thư mục backup.

**Khôi phục**: dừng app → chép đè các file trên → chạy `scripts\check_consistency.py`. Nếu báo lệch, mở trang *Quản trị dữ liệu* → "Sửa lệch nhanh", hoặc "Đồng bộ lại toàn bộ".

**Không** chạy `scripts\build_catalog.py --force` trên DB đang dùng: lệnh này xoá DB cũ, **mất mọi review người dùng** (`scripts/build_catalog.py` dòng mô tả `--force`).

## 7. Log và giám sát

| File | Nội dung | Ghi bởi |
|---|---|---|
| `logs/requests.jsonl` | Mỗi lượt chat: route, nhãn, latency, thời gian từng bước, mã băm phiên, mã băm ảnh, **200 ký tự đầu tin nhắn** | `ShopAgent._log` |
| `runtime/logs/review_ops.jsonl` | Mỗi thao tác review: op, review_id, ok/lỗi, thời gian từng bước, số cache bị xoá | `ReviewService._log` |
| `runtime/logs/llm_calls.jsonl` | Mỗi lời gọi Gemini: model, token, latency, lỗi (key đã bị che) | `LLMGateway._log` |
| `runtime/logs/chay_api.log`, `chay_ui.log` | Đầu ra của demo cũ | `scripts/chay_du_an.py` |

Đếm lời gọi Gemini trong ngày (để không vượt quota 20/ngày/model): lọc `runtime/logs/llm_calls.jsonl` theo trường `ts` (`CLAUDE.md`).

## 8. Xử lý sự cố thường gặp

| Triệu chứng | Nguyên nhân | Cách xử lý | Nguồn |
|---|---|---|---|
| Trang báo "Chưa có cơ sở dữ liệu `msa.sqlite`…" | Chưa dựng dữ liệu | Chạy mục 2 bước 3 | `app/resources.py` `db_con` |
| "Tìm bằng ảnh chưa sẵn sàng" | Thiếu `data/indexes/unified_dinov2_s/config.json` | `scripts\build_unified_index.py --model dinov2_s` | `get_visual`, `shop_agent._image` |
| Câu trả lời mở đầu "Trợ lý AI tạm thời không khả dụng, nên mình trích nguyên văn…" | Gemini hết quota/lỗi, mạch ngắt đang mở (hết quota ngày: 1 giờ) | Chờ; hoặc chạy `mock` khi demo; hoặc đổi `GEMINI_MODEL` | `src/msa/rag/grounded.py` |
| `UnicodeEncodeError` khi chuyển hướng output ra file | Windows không mặc định UTF-8 | Đặt `PYTHONUTF8=1` (file `.bat` đã đặt) | `CLAUDE.md` |
| Không tải được model khi chạy | `.bat` đặt `HF_HUB_OFFLINE=1` mà model chưa có trong cache | Chạy một lần không có biến này để tải model | `CHAY_WEB.bat` |
| "Cổng đang bận" khi chạy demo cũ | API/UI cũ còn chạy | `DUNG_DU_AN.bat` | `scripts/chay_du_an.py` `port_busy`, `stop` |
| `import torch` lỗi khi chạy test lúc API đang mở | 2 tiến trình cùng nạp torch | Tắt API trước khi chạy test | `CLAUDE.md` |
| Kiểm tra báo SQLite ⇄ Chroma lệch | Tiến trình bị dừng giữa chừng | Trang Quản trị → "Sửa lệch nhanh" | `review_service.py` `repair` |

---
[← 08 API](08_TAI_LIEU_API.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [10 – Bảo mật & hiệu năng](10_BAO_MAT_VA_HIEU_NANG.md)
