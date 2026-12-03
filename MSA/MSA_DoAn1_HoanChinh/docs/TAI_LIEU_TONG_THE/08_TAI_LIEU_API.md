# 08 – Tài liệu API

[← 07 Chức năng](07_CHUC_NANG_VA_LUONG_HOAT_DONG.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [09 – Cài đặt & vận hành](09_HUONG_DAN_CAI_DAT_VA_VAN_HANH.md)

## 1. Phạm vi

- API HTTP duy nhất của dự án là **FastAPI** trong `src/msa/api/main.py` (hàm `create_app`). API này phục vụ **giao diện Gradio cũ** (`02_TuanDat/app/app.py`) và test tích hợp `tests/integration/test_flows.py`.
- **App Streamlit chính không gọi API này.** Nó gọi thẳng module Python (xem [03](03_KIEN_TRUC_HE_THONG.md) mục 4). Vì vậy các chức năng CRUD review, tóm tắt, trang Cửa hàng **không có endpoint**.
- Chạy: `uvicorn msa.api.main:app --app-dir src --port 8000`, hoặc `CHAY_DU_AN.bat`. Tài liệu tự sinh (Swagger): `http://127.0.0.1:8000/docs`.
- Thiết kế hợp đồng gốc có thêm file `01_Trung/docs/openapi_contract.yaml`. Mức khớp giữa file đó và code: **CHUA XAC MINH** từng trường; bảng dưới đây lấy theo **code**.

## 2. Xác thực, phân quyền, CORS

| Hạng mục | Thực tế | Bằng chứng |
|---|---|---|
| Authentication | **Không có**: mọi endpoint mở | Không có dependency/middleware auth trong `main.py` |
| Authorization | **Không có** | – |
| CORS | **Không cấu hình** `CORSMiddleware`; trình duyệt từ domain khác sẽ bị chặn theo mặc định, còn gọi từ server/Gradio thì không ảnh hưởng | Tìm "cors" trong code: không có kết quả |
| Rate limit vào API | **Không có** | – |
| Giới hạn phiên `/chat` | Tối đa 1.000 phiên trong bộ nhớ (`MAX_SESSIONS`) | `main.py` |

## 3. Định dạng response chung

Mọi endpoint nghiệp vụ trả về JSON theo hợp đồng §5.2 (`00_Chung/00_THIET_KE_CHUNG.md`), tạo bởi hàm `_resp`:

```json
{
  "route": "visual | search | compare | qa | <route của /chat>",
  "confidence": 0.0,
  "source": "internal | gemini | cache | fallback",
  "answer": "câu trả lời tiếng Việt",
  "items": [ { "product_id": "...", "title": "...", "score": 0.0 } ],
  "citations": [],
  "latency_ms": 12.3,
  "request_id": "uuid",
  "error": { "code": "...", "message": "..." }
}
```

`error` chỉ có khi lỗi. Mỗi request ghi 1 dòng JSON vào `<MSA_LOG_DIR>/requests.jsonl` (mặc định `runtime/logs/`), gồm thời điểm, endpoint, mã HTTP, route, source, độ tin cậy, latency, số item và mã lỗi.

## 4. Danh sách endpoint

| # | Method | Đường dẫn | Mục đích | Module xử lý |
|---|---|---|---|---|
| 1 | GET | `/health` | Trạng thái backend | `main.py` |
| 2 | GET | `/products/{product_id}` | Thông tin 1 SP | `State.catalog` |
| 3 | POST | `/search/image` | Tìm bằng ảnh | `validation.validate_image` + `State.visual` |
| 4 | POST | `/search/text` | Tìm bằng chữ + bộ lọc | `text_search.TextSearcher` |
| 5 | POST | `/compare` | So sánh 2–3 SP (+ gợi ý) | `compare.compare_products`, `recommend.recommend` |
| 6 | POST | `/qa` | Hỏi đáp về SP | `State.qa` (RAGPipeline hoặc stub) |
| 7 | POST | `/chat` | Hội thoại có router | `State.agent` (Router + Agent của Trung) |

### 4.1 `GET /health`
- **Response 200**: `{"status":"ok","catalog_loaded":bool,"visual_loaded":bool,"qa_backend":str|null,"agent_loaded":bool, "visual":{backend,tau_v}?, "visual_error"?, "llm":{model,mock}?}`

### 4.2 `GET /products/{product_id}`
- **200**: toàn bộ trường của SP trong catalog parquet, `reviews` cắt còn 5 cái đầu.
- **404**: `{"error":{"code":"not_found","message":"Không tìm thấy sản phẩm."}}`

### 4.3 `POST /search/image` (multipart/form-data)

| Trường | Kiểu | Bắt buộc | Mặc định |
|---|---|---|---|
| `file` | tệp ảnh | có | – |
| `k` | int | không | 10 (giới hạn 1–50) |
| `product_type` | str | không | – |
| `session_id` | str | không | – (lưu kết quả cho `/chat` "đôi thứ 2") |

| Mã HTTP | Khi nào | `error.code` |
|---|---|---|
| 200 | Thành công, `items` kèm `score` | – |
| 200 | top-1 < τ_v | `not_product` |
| 400 | Ảnh không hợp lệ | `empty_file`, `too_large`, `not_an_image`, `unsupported_format`, `corrupted`, `too_small`, `too_many_pixels`, `bad_aspect`, `blank_image` |
| 422 | Thiếu tệp | `missing_file` |
| 503 | Chưa có index ảnh | `visual_unavailable` |

### 4.4 `POST /search/text` (JSON)

```json
{ "query": "giày sneaker trắng nam", "k": 10, "auto_filters": false,
  "filters": { "product_type": null, "sub_category": null, "colors": [], "gender": null,
               "include_unisex": true, "price_min": null, "price_max": null, "size": null } }
```
- `k` 1–50; `auto_filters=true` tự đọc bộ lọc từ câu tiếng Việt (`parse_filters_vi`).
- **200**: `items`, `applied_filters`. Không có kết quả → "Không có sản phẩm nào khớp bộ lọc." (kèm ghi chú nếu lọc giá mà catalog không có giá).

### 4.5 `POST /compare` (JSON)

```json
{ "product_ids": ["fpi_1163", "fpi_1164"], "needs": "đi làm, cần êm", "use_llm": false }
```

| Mã | Khi nào | `error.code` |
|---|---|---|
| 200 | `table` (rows × columns), `items`; có `needs` thì thêm `recommendation` | – |
| 400 | Không phải 2–3 SP khác nhau | `bad_count` |
| 400 | SP không tồn tại | `not_found` |
| 400 | Khác nhóm (vd giày với áo) | `mixed_types` |

### 4.6 `POST /qa` (JSON)
```json
{ "question": "Vải có dày không?", "product_id": "shopee_18390665755" }
```
- **200**: `answer`, `citations`, `confidence` = điểm retrieval, `refused` (bool), `llm_error` khi LLM lỗi.
- Backend theo `MSA_QA_BACKEND`: `rag` (mặc định, `RAGPipeline` trên kho `03_Chien/data/kb/chunks.jsonl`) hoặc `stub`. RAG nạp lỗi thì tự lùi về `stub` và ghi lý do vào `qa_backend`.

### 4.7 `POST /chat` (JSON)
```json
{ "message": "so sánh đôi thứ 1 và thứ 2", "session_id": "abc", "product_id": null }
```
- **200**: route do router chọn (7 giá trị: `visual|qa|search|compare|gemini_chitchat|gemini_ood|clarify`), `answer`, `items`, `citations`; thêm `store_fact_flags`, `tokens_in/out`, `llm_error` khi có.
- `/chat` **không nhận ảnh** (`image=None`). Muốn tìm bằng ảnh thì gọi `/search/image` kèm cùng `session_id`.

## 5. Lỗi chung

| Mã | Khi nào |
|---|---|
| 422 | Body không đúng kiểu → `bad_request` kèm mô tả trường lỗi (handler `_validation`) |
| 500 | Lỗi không bắt được – **không có handler riêng**; FastAPI trả mặc định (**CHUA XAC MINH** nội dung trả về khi gặp lỗi này) |

## 6. Biến môi trường của API

`MSA_SHARED_DATA`, `MSA_CATALOG`, `MSA_IMAGES_ROOT`, `MSA_VISUAL_INDEX`, `MSA_VISUAL_BACKEND` (`khoa` | `clip`), `MSA_QA_BACKEND` (`rag` | `stub`), `MSA_RAG_DENSE` (`1` | `0`), `MSA_RUNTIME_DIR`, `MSA_LOG_DIR`, `MSA_CACHE_DIR`, `MSA_TAU_V` (mặc định 0,25 khi searcher không mang τ_v riêng), `MSA_TAU_R` (0,35), `MSA_LLM_MOCK`, `GEMINI_API_KEY`. Nguồn: docstring đầu `src/msa/api/main.py`. Chi tiết ở [09](09_HUONG_DAN_CAI_DAT_VA_VAN_HANH.md).

---
[← 07 Chức năng](07_CHUC_NANG_VA_LUONG_HOAT_DONG.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [09 – Cài đặt & vận hành](09_HUONG_DAN_CAI_DAT_VA_VAN_HANH.md)
