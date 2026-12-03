# 05 – Hướng dẫn đọc mã nguồn

[← 04 Công nghệ](04_CONG_NGHE_SU_DUNG.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [06 – Cơ sở dữ liệu](06_TAI_LIEU_CO_SO_DU_LIEU.md)

## 1. Cây thư mục (gốc dự án `MSA/MSA_DoAn1_HoanChinh/`)

```text
MSA_DoAn1_HoanChinh/
├── app/                    # GIAO DIỆN Streamlit (hệ thống chính)
│   ├── main.py             #   điểm vào: khai báo 5 trang
│   ├── resources.py        #   nạp model/kết nối đúng 1 lần (st.cache_resource)
│   ├── ui_common.py        #   thành phần giao diện dùng chung (ảnh, sao, nhãn nguồn)
│   └── views/              #   shop.py, chat.py, products.py, product_detail.py, admin.py
├── src/msa/                # LÕI NGHIỆP VỤ – package Python duy nhất (54 file, 7.498 dòng)
│   ├── agent/              #   Agent + router ý định + bộ nhớ phiên
│   ├── rag/                #   hỏi đáp dựa trên review (RAG) + guard trích dẫn
│   ├── store/              #   SQLite, Chroma, CRUD review, cache, phạm vi
│   ├── search/             #   tìm bằng ảnh (FAISS) + cải tiến
│   ├── embed/              #   bộ mã hoá ảnh (torch/ONNX) + cache theo hash
│   ├── api/                #   FastAPI (demo cũ) + tìm chữ, so sánh, kiểm ảnh
│   ├── data/               #   chuyển đổi dataset, taxonomy 2 cấp
│   ├── eval/               #   hàm tính độ đo (Recall@K, MRR…)
│   ├── llm_gateway.py      #   cổng gọi Gemini duy nhất
│   ├── paths.py            #   mọi đường dẫn + đọc .env
│   └── textnorm.py         #   chuẩn hoá tiếng Việt (bỏ dấu, teencode)
├── scripts/                # dựng dữ liệu, kiểm đồng bộ, khởi chạy (11 file)
├── eval/                   # script đánh giá/đo hiệu năng của app (14 file)
├── tests/                  # test tự động: app/ (13 file) + integration/ (4 file)
├── results/                # SỐ ĐO của app (JSON/CSV/MD) – TONG_HOP_KET_QUA_APP.md
├── data/                   # (không commit) msa.sqlite, chroma/, indexes/, images/, backup/, models/
├── runtime/                # (không commit) cache SQLite + log Gemini/review
├── logs/                   # (không commit) requests.jsonl của agent
├── 00_Chung/ … 05_Hoang/   # sản phẩm 3 tuần đầu của từng thành viên (tài liệu, eval, kết quả đo)
├── .streamlit/config.toml  # cấu hình Streamlit (localhost:8501, tắt telemetry)
├── CHAY_WEB.bat            # chạy app Streamlit
├── CHAY_DU_AN.bat / DUNG_DU_AN.bat   # chạy/dừng demo cũ (FastAPI + Gradio)
├── requirements.txt, pytest.ini, CLAUDE.md, README.md, BAO_CAO_TONG_HOP.md
└── .env                    # (bí mật, không commit) GEMINI_API_KEY, GEMINI_MODEL, MSA_SHARED_DATA, MSA_RAW_DIR
```

Bằng chứng: liệt kê thư mục thực tế ngày 03/12/2026; số file/dòng đếm bằng script. `.gitignore` ở `D:\Do_an_1\.gitignore` loại `data/`, `runtime/`, `logs/`, `.env`.

## 2. Bản đồ phụ thuộc giữa các module

```mermaid
flowchart LR
    subgraph app
        views --> resources
    end
    resources --> shop_agent & grounded & review_service & visual & llm_gateway & product_query
    shop_agent[agent/shop_agent] --> intent_clf[agent/intent_clf] --> router[agent/router]
    shop_agent --> session_memory[agent/session_memory]
    shop_agent --> product_query[api/product_query] & compare[api/compare] & validation[api/validation]
    grounded[rag/grounded] --> review_retriever[rag/review_retriever] --> bm25_cache[store/bm25_cache] --> retriever[rag/retriever]
    review_retriever --> review_vectors[store/review_vectors]
    grounded --> answer_cache[store/answer_cache]
    grounded --> pipeline[rag/pipeline]
    review_service[store/review_service] --> db[store/db] & review_vectors & bm25_cache & answer_cache
    visual[search/visual] --> image_embedders[embed/image_embedders]
    resources --> cache[embed/cache] --> image_embedders
    llm_gateway --> GEM[(Gemini)]
    router & intent_clf & product_query --> textnorm
    db & review_vectors & visual --> paths
```

## 3. Mô tả từng module của `src/msa/`

### 3.1 `agent/` – điều phối hội thoại

| File | Class / hàm chính | Làm gì |
|---|---|---|
| `shop_agent.py` (335 dòng) | `ShopAgent.handle`, `_image`, `choose`, `_text`, `_qa`, `_search`, `_compare`, `_gemini`; `catalog_frame`, `build_agent`, `load_gate` | Agent của app: nhận chữ/ảnh, chọn luồng, gọi công cụ, gắn nhãn nguồn, ghi log |
| `intent_clf.py` (170) | `IntentRouter.route`, `LRIntentClassifier`, `llm_route` | Phân loại ý định 3 tầng: luật → LogisticRegression → Gemini (khi tự tin < 0,6) |
| `router.py` (346) | `Router` (luật từ khoá), `Agent` (agent cũ cho API), `find_store_facts`, `CLARIFY_TEXT` | Luật regex trên văn bản đã bỏ dấu; phát hiện câu Gemini nêu giá/size/tồn kho |
| `session_memory.py` (89) | `resolve_product_ref`, `resolve_compare_refs`, `SessionMemory` | Hiểu "đôi thứ 2", "cái vừa tìm" dựa trên danh sách kết quả gần nhất |
| `intent_embed.py` (45) | `PrototypeIntentEmbedder` | Phân loại bằng embedding (tuỳ chọn, không dùng mặc định) |

### 3.2 `rag/` – hỏi đáp dựa trên review

| File | Class / hàm chính | Làm gì |
|---|---|---|
| `grounded.py` (522) | `GroundedQA.answer`, `summarize`; `guard`, `CircuitBreaker`, `extractive_answer`, `review_stats`, `format_citation` | Lõi Module 2: lấy review, gọi LLM, kiểm trích dẫn bằng code, ngắt mạch khi Gemini lỗi, chế độ trích nguyên văn, tóm tắt ưu/nhược |
| `review_retriever.py` (38) | `ReviewHybridRetriever.search` | Ghép BM25 theo SP với vector Chroma bằng RRF (k=60), lấy top-5 |
| `retriever.py` (216) | `BM25Retriever`, `TfidfRetriever`, `DenseRetriever`, `HybridRetriever`, `STEmbedder` | Bộ truy xuất dùng chung (của Chiến) |
| `pipeline.py` (178) | `RAGPipeline`, `TOPIC_PATTERNS`, `load_prompt_blocks` | Pipeline RAG cũ cho API; nạp khối prompt |
| `ollama_llm.py` (50) | `OllamaLLM`, `get_local_llm` | LLM chạy máy qua Ollama – chỉ bật khi đặt `MSA_LOCAL_LLM` |
| `fallback.py`, `llm.py`, `ingest.py`, `data.py` | – | Nhánh Gemini fallback, LLM giả, chia chunk, nạp ViMRHP cho API cũ |

### 3.3 `store/` – dữ liệu và đồng bộ

| File | Class / hàm chính | Làm gì |
|---|---|---|
| `db.py` (160) | `SCHEMA`, `connect`, `transaction`, `insert_*`, `refresh_has_reviews`, `active_reviews`, `set_collection` | Định nghĩa 4 bảng SQLite, mở kết nối (WAL), giao dịch `BEGIN IMMEDIATE` |
| `review_service.py` (283) | `ReviewService.add_review`, `update_review`, `delete_review`, `check`, `repair`, `resync_all`; `ReviewValidationError`, `ReviewSyncError` | **Module 1**: CRUD review đồng bộ SQLite ⇄ Chroma ⇄ BM25 ⇄ cache |
| `review_vectors.py` (124) | `ReviewVectorStore.upsert/delete/query/reset/all_ids`, `get_text_embedder` | Bọc collection Chroma `reviews__<model>` |
| `bm25_cache.py` (60) | `ProductBM25Cache` | BM25 riêng cho từng SP, dựng lười, dựng lại khi review đổi |
| `answer_cache.py` (77) | `AnswerCache.get/put/invalidate_product` | Cache câu trả lời theo (SP, câu hỏi chuẩn hoá, cấu hình) |
| `catalog.py` (132) | `ProductFilter`, `list_products`, `product_reviews`, `filter_options`, `collection_products` | Truy vấn danh sách SP/review cho giao diện |
| `scope.py` (36) | `expanded_sub` | Quy tắc mở phạm vi (trang sức, tất… = phụ kiện) |
| `vi_embedder.py` (39) | `PyviSTEmbedder` | Embedder tiếng Việt có tách từ (ứng viên, không dùng mặc định) |

### 3.4 `search/`, `embed/` – tìm bằng ảnh

| File | Class / hàm chính | Làm gì |
|---|---|---|
| `search/visual.py` (150) | `VisualSearcher.load/search/type_gate/query` | FAISS `IndexFlatIP` (cosine), lọc theo nhóm, ngưỡng τ_v |
| `search/improvements.py` (77) | `bbox_crop`, `embed_tta_hflip`, `LinearAdapter` | Cải tiến đã thử ở tuần 3 (crop, TTA, adapter) |
| `embed/image_embedders.py` (275) | `REGISTRY`, `get_embedder`, `TorchEmbedder`, `DummyEmbedder` | Đăng ký 8 model ảnh (resnet50, clip_b32, clip_b16, openclip_b32_laion2b, siglip_b16, fashionclip, marqo_fashionsiglip, dinov2_s); tiền xử lý chung (đệm vuông, resize) |
| `embed/cache.py` (72) | `CachedImageEmbedder` | Cache embedding theo SHA-256 của ảnh (LRU trong RAM) |
| `embed/onnx_embedder.py` (56) | `OnnxImageEmbedder` | Bản ONNX fp32/int8 (không dùng mặc định) |

### 3.5 `api/` – FastAPI và công cụ tìm/so sánh

| File | Class / hàm chính | Làm gì |
|---|---|---|
| `main.py` (427) | `create_app`, `State`, 7 endpoint | API demo cũ (xem [08](08_TAI_LIEU_API.md)) |
| `product_query.py` (422) | `parse_query`, `PreciseSearcher.search_with_info`, `describe` | Tìm chính xác theo ~28 loại cụ thể + màu + giới tính; dùng cả trong app Streamlit |
| `text_search.py` (236) | `Filters`, `parse_filters_vi`, `TextSearcher.search` | Tìm TF-IDF + bộ lọc (bản cũ), tuỳ chọn đa dạng hoá |
| `compare.py` (99) | `compare_products`, `CompareError` | Bảng so sánh 2–3 SP lấy từ dữ liệu |
| `validation.py` (99) | `validate_image`, `MESSAGES` | Kiểm tra ảnh tải lên, thông báo lỗi tiếng Việt |
| `recommend.py` (119) | `recommend`, `rule_recommend`, `check_grounded` | Gợi ý "nên chọn cái nào" dựa trên bảng so sánh (chỉ dùng ở API) |
| `searchers.py` (219) | `get_visual_searcher`, `ClipFaissSearcher`, `DummyVisualSearcher` | Chọn bộ tìm ảnh cho API |

### 3.6 Module dùng chung

| File | Làm gì |
|---|---|
| `llm_gateway.py` (423) | `LLMGateway.generate`: gọi Gemini REST qua httpx, header `x-goog-api-key`, timeout 30 s, retry có backoff + jitter, giới hạn mặc định 4 lời gọi/phút (`GEMINI_RPM`), cache SQLite, che key trong log, chế độ giả lập `MSA_LLM_MOCK=1` |
| `paths.py` (159) | Tất cả đường dẫn (`db_path`, `chroma_dir`, `unified_index_dir`…), đọc `.env` (`load_env_paths` không bao giờ đọc key), `resolve_image` |
| `textnorm.py` (49) | `normalize`, `strip_accents` – bỏ dấu, chuẩn hoá teencode |
| `data/taxonomy.py`, `data/converters.py`, `data/schema_adapters.py`, `data/pipeline.py` | Taxonomy 2 cấp, chuyển dataset công khai về schema chuẩn |
| `eval/metrics.py`, `eval/visual_metrics.py`, `eval/weighted_scoring.py`, `eval/run_eval.py` | Hàm tính độ đo và bảng chấm điểm có trọng số |

## 4. Giao diện (`app/`)

| File | Nội dung |
|---|---|
| `main.py` | Thêm `app/` và `src/` vào `sys.path`, nạp biến `MSA_*` từ `.env`, khai báo 5 trang bằng `st.navigation` |
| `resources.py` | `db_con`, `get_gateway`, `get_review_service`, `get_qa`, `get_visual`, `get_agent`, `get_precise` – mỗi thứ nạp 1 lần |
| `views/shop.py` | Trang mặc định: SP của bộ sưu tập, tìm chính xác, mở chi tiết |
| `views/chat.py` | Khung chat, đính kèm 1 ảnh (jpg/jpeg/png/webp), nút chọn SP, "Hỏi về SP này", xoá hội thoại |
| `views/products.py` | Danh sách SP, lọc nguồn/nhóm/loại/màu/có review, tìm theo tên, phân trang |
| `views/product_detail.py` | Thông tin SP, thống kê sao, nút tóm tắt AI, ô hỏi đáp, form thêm/sửa review, hộp xác nhận xoá |
| `views/admin.py` | Kiểm SQLite ⇄ Chroma, "Sửa lệch nhanh", "Đồng bộ lại toàn bộ", nhật ký thao tác |

## 5. Script (`scripts/`) và đánh giá (`eval/`)

| Script | Mục đích | Có ghi dữ liệu? |
|---|---|---|
| `build_catalog.py` | Dựng `data/msa.sqlite` từ catalog đã làm sạch + ViMRHP | **Có** – `--force` xoá DB cũ, **mất review người dùng** |
| `download_vimrhp_images.py` | Tải 428 ảnh Shopee | Có (ảnh) |
| `import_extra_images.py` | Nhập SP từ thư mục ảnh ngoài (đã nhập 265) | **Có** (SQLite) |
| `tag_collection.py` | Gắn bộ sưu tập cho trang Cửa hàng | **Có** |
| `expand_scope.py` | Áp quyết định mở phạm vi lên DB đang có | **Có** |
| `build_unified_index.py` | Dựng index FAISS ảnh | Có (index) |
| `build_review_vectors.py` | Mã hoá toàn bộ review vào Chroma | **Có** (Chroma) |
| `check_consistency.py` | So tập `review_id` SQLite với Chroma, exit 0 nếu khớp | Không |
| `bench_crud.py` | Đo độ trễ CRUD trên **bản sao** dữ liệu | Không (dùng bản sao) |
| `export_onnx.py` | Xuất DINOv2-S sang ONNX | Có (model) |
| `chay_du_an.py` | Trình chạy cho `CHAY_DU_AN.bat` | Không |
| `eval/*.py` (14 file) | Đánh giá RAG, router, retrieval, tìm kiếm, latency, RAM, tối ưu | Ghi vào `results/`; một số gọi Gemini thật (tốn quota) |

## 6. Gợi ý: "Muốn sửa X thì mở file nào?"

| Muốn thay đổi | Mở file |
|---|---|
| Câu chữ trên giao diện | `app/views/*.py`, `app/ui_common.py` |
| Cách trợ lý chọn luồng | `src/msa/agent/shop_agent.py`, `src/msa/agent/intent_clf.py`, `src/msa/agent/router.py` |
| Câu trả lời hỏi đáp / prompt | `03_Chien/prompts/rag_grounded_v2.md`, `src/msa/rag/grounded.py` |
| Quy tắc review (độ dài, sao) | `src/msa/store/review_service.py` |
| Bảng/trường CSDL | `src/msa/store/db.py` (xem [06](06_TAI_LIEU_CO_SO_DU_LIEU.md) mục 6) |
| Ngưỡng ảnh τ_v, δ | `results/agent/visual_gate.json` (sinh bởi `eval/calibrate_visual_gate.py`) |
| Model Gemini, số lần retry | `.env` (`GEMINI_MODEL`), biến `GEMINI_MAX_RETRIES` |
| Đường dẫn dữ liệu | `.env` + `src/msa/paths.py` |

---
[← 04 Công nghệ](04_CONG_NGHE_SU_DUNG.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [06 – Cơ sở dữ liệu](06_TAI_LIEU_CO_SO_DU_LIEU.md)
