# 04 – Công nghệ sử dụng

[← 03 Kiến trúc](03_KIEN_TRUC_HE_THONG.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [05 – Đọc mã nguồn](05_HUONG_DAN_DOC_MA_NGUON.md)

Phiên bản lấy từ `requirements.txt` ở gốc dự án. File này ghi chú là được "ghim theo bản THẬT đang cài trong .venv (Python 3.11.9, 30/11/2026)". Vị trí sử dụng được xác định bằng cách tìm câu lệnh `import` trong code.

## 1. Ngôn ngữ và nền tảng

| Thành phần | Phiên bản | Ghi chú | Bằng chứng |
|---|---|---|---|
| Python | 3.11.9 (`.venv` trên máy Windows) | `README.md` mục 2 còn ghi "Python 3.13" → **không khớp**, xem [12](12_KIEM_TOAN_KY_THUAT.md) | `CLAUDE.md` mục Môi trường |
| Hệ điều hành chạy demo | Windows (file `.bat`, `chcp 65001`) | `scripts/chay_du_an.py` cũng chạy được trên Linux/macOS | `CHAY_WEB.bat`, docstring `chay_du_an.py` |
| SQL | SQLite (thư viện chuẩn `sqlite3`) | Chế độ WAL, bật khoá ngoại | `src/msa/store/db.py` |
| Markdown / JSON / JSONL | Tài liệu, cấu hình, log, bộ đánh giá | – | `results/`, `eval/`, `logs/` |
| Batch script Windows | Khởi chạy một chạm | – | `CHAY_WEB.bat`, `CHAY_DU_AN.bat`, `DUNG_DU_AN.bat` |

## 2. Thư viện theo vai trò

| Thư viện | Phiên bản | Vai trò bằng lời thường | Dùng ở đâu |
|---|---|---|---|
| **streamlit** | 1.67.0 | Dựng giao diện web bằng Python | `app/main.py`, `app/resources.py`, `app/ui_common.py`, `app/views/*.py` |
| **fastapi** | 0.162.0 | Khung viết API web (demo cũ) | `src/msa/api/main.py` |
| **uvicorn** | 0.54.0 | Máy chủ chạy FastAPI | `scripts/chay_du_an.py` |
| **pydantic** | 2.14.4 | Kiểm tra kiểu dữ liệu request của API | `src/msa/api/main.py` |
| gradio | 6.31.0 (chỉ ghim trong `05_Hoang/repo_skeleton/requirements.txt`, không có trong `requirements.txt` gốc) | Giao diện demo cũ | `02_TuanDat/app/app.py` |
| **torch** | 2.15.0 | Chạy mạng nơ-ron (embedding ảnh, văn bản) | `src/msa/embed/image_embedders.py`, `src/msa/rag/retriever.py`, `src/msa/store/vi_embedder.py`, `src/msa/api/searchers.py` |
| torchvision | 0.29.2 | Phụ thuộc của torch/timm; code không import trực tiếp | – |
| **transformers** | 5.22.1 | Nạp DINOv2 (`facebook/dinov2-small`) và CLIP | `src/msa/embed/image_embedders.py`, `src/msa/api/searchers.py` |
| **sentence-transformers** | 6.2.0 | Mã hoá câu tiếng Việt (`intfloat/multilingual-e5-small`) | `src/msa/rag/retriever.py`, `src/msa/store/vi_embedder.py`, `src/msa/agent/intent_embed.py` |
| open_clip_torch | 3.3.0 | Model CLIP/SigLIP để so sánh (benchmark) | `src/msa/embed/image_embedders.py` |
| timm | 1.0.31 | Model ResNet-50 (benchmark) | `src/msa/embed/image_embedders.py` |
| **faiss-cpu** | 1.15.1 | Tìm vector ảnh gần nhất (`IndexFlatIP`) | `src/msa/search/visual.py`, `scripts/build_unified_index.py` |
| **chromadb** | 1.5.9 | CSDL vector cho review (thêm/xoá theo `review_id`) | `src/msa/store/review_vectors.py` |
| **scikit-learn** | 1.9.1 | TF-IDF, LogisticRegression cho router | `src/msa/agent/intent_clf.py`, `src/msa/api/text_search.py`, `src/msa/rag/retriever.py` |
| numpy | 2.4.6 | Tính toán mảng | nhiều file |
| pandas | 3.0.5 | Bảng dữ liệu catalog | `src/msa/agent/shop_agent.py`, `src/msa/api/*.py`, `src/msa/search/visual.py` |
| pyarrow | 26.0.1 | Đọc/ghi file `.parquet` | `src/msa/data/converters.py`, `scripts/import_extra_images.py` |
| pillow | 12.3.0 | Đọc/kiểm tra ảnh | `src/msa/api/validation.py`, `src/msa/embed/image_embedders.py` |
| ImageHash | 4.3.2 | So khớp ảnh trùng (pHash/dHash) | `scripts/import_extra_images.py` |
| onnxruntime / onnx | 1.32.0 / 1.23.2 | Thử tăng tốc encoder ảnh (đã đo, **không dùng mặc định**) | `src/msa/embed/onnx_embedder.py`, `scripts/export_onnx.py` |
| pyvi | 0.1.1 | Tách từ tiếng Việt cho model `vietnamese-bi-encoder` (đã đo, không chọn) | `src/msa/store/vi_embedder.py` |
| **httpx** | 0.28.1 | Gọi HTTP tới Gemini, Ollama; UI Gradio gọi API | `src/msa/llm_gateway.py`, `src/msa/rag/ollama_llm.py`, `02_TuanDat/app/app.py` |
| requests | 2.34.2 | Tải ảnh Shopee; đo RAM | `scripts/download_vimrhp_images.py`, `eval/measure_app_ram.py` |
| huggingface_hub | 2.4.0 | Tải dataset/model từ HuggingFace | `src/msa/data/pipeline.py` |
| psutil | 7.2.2 | Đo RAM, ghim CPU khi đo hiệu năng | `eval/*.py`, `scripts/chay_du_an.py` |
| jsonschema | 4.26.0 | Kiểm tra bản ghi SP theo schema chuẩn | `src/msa/data/schema_adapters.py` |
| pytest | 9.1.1 | Chạy kiểm thử tự động | `tests/`, `pytest.ini` |

## 3. Mô hình AI

| Mô hình | Loại | Vai trò | Trạng thái | Bằng chứng |
|---|---|---|---|---|
| `facebook/dinov2-small` (DINOv2-S, 384 chiều) | Embedding ảnh | Tìm SP bằng ảnh trong app | **Đang dùng** | `app/resources.py` `get_visual`; `src/msa/embed/image_embedders.py` `REGISTRY["dinov2_s"]` |
| `intfloat/multilingual-e5-small` | Embedding văn bản | Vector review (Chroma) | **Đang dùng** (mặc định `MSA_REVIEW_EMBEDDER=e5_small`) | `src/msa/store/review_vectors.py` `TEXT_MODELS` |
| `gemini-3.5-flash-lite` | LLM (dịch vụ Google) | Sinh câu trả lời RAG, tóm tắt, chitchat, router tầng 3 | **Đang dùng** (mặc định trong `app/resources.py`) | `app/resources.py` `get_gateway` |
| `gemini-3.5-flash` | LLM | Giám khảo chấm RAG (đánh giá) | Chỉ dùng khi đánh giá | `results/rag/rag_llm_judge.json` |
| FashionCLIP, CLIP B/32, CLIP B/16, OpenCLIP B/32 LAION-2B, SigLIP B/16, ResNet-50, Marqo-FashionSigLIP | Embedding ảnh | Benchmark so sánh (Khoa) | Không dùng trong app | `REGISTRY` trong `image_embedders.py`; `04_Khoa/results/` |
| `bkai-foundation-models/vietnamese-bi-encoder` | Embedding văn bản | Ứng viên so sánh | Đã đo, không chọn (mã hoá chậm 2,8×) | `results/rag/retrieval_compare.md` |
| Ollama `qwen2.5:1.5b` | LLM chạy máy | LLM dự phòng | **Tắt** (p50 10,9 s, chỉ 6,7% còn trích dẫn hợp lệ) | `results/rag/bench_ollama.json` |
| LogisticRegression + TF-IDF ký tự | Phân loại ý định | Router tầng 2 | Đang dùng, huấn luyện lúc khởi động từ file seed | `src/msa/agent/intent_clf.py` |

Tên model Gemini 3.5: dự án tự ghi `[cần xác minh] tên model theo tài liệu Google hiện hành` (`src/msa/llm_gateway.py` dòng `DEFAULT_MODEL`). Thông tin giá API: **CHUA XAC MINH**.

## 4. Thư viện có trong code nhưng lệch với tài liệu

| Vấn đề | Chi tiết | Bằng chứng |
|---|---|---|
| Hai file requirements | `requirements.txt` (gốc, cho app Streamlit) và `05_Hoang/repo_skeleton/requirements.txt` (cho demo cũ). `CHAY_DU_AN.bat` hướng dẫn cài file thứ hai | `CHAY_DU_AN.bat` dòng "pip install -r 05_Hoang\repo_skeleton\requirements.txt" |
| numpy | `CLAUDE.md`: phải dùng 2.4.6 vì 2.5.x cần Python ≥ 3.12; `requirements.txt` gốc đã ghim 2.4.6 | `CLAUDE.md` |
| gradio | Không có trong `requirements.txt` gốc | `requirements.txt` |

---
[← 03 Kiến trúc](03_KIEN_TRUC_HE_THONG.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [05 – Đọc mã nguồn](05_HUONG_DAN_DOC_MA_NGUON.md)
