# 07 – Chức năng và luồng hoạt động

[← 06 CSDL](06_TAI_LIEU_CO_SO_DU_LIEU.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [08 – API](08_TAI_LIEU_API.md)

Quyền sử dụng: hệ thống **không có đăng nhập**. Mọi chức năng dưới đây đều dành cho **bất kỳ ai mở được trang web** (xem [10](10_BAO_MAT_VA_HIEU_NANG.md)).
"Frontend" là trang Streamlit; "Backend" là module Python chạy trong cùng tiến trình (xem [03](03_KIEN_TRUC_HE_THONG.md)).

## 1. Danh sách chức năng đã xác minh

| Mã | Chức năng | Trang | Trạng thái | Test chứng minh |
|---|---|---|---|---|
| F01 | Xem cửa hàng theo bộ sưu tập, tìm chính xác | Cửa hàng | Đã hoàn thành | `tests/app/test_streamlit_pages.py`, `test_product_query.py` |
| F02 | Danh sách SP: lọc nguồn/nhóm/loại/màu/có review, tìm tên, phân trang | Sản phẩm | Đã hoàn thành | `test_store_layer.py`, `test_streamlit_pages.py` |
| F03 | Xem chi tiết SP + thống kê sao | Chi tiết & review | Đã hoàn thành | `test_streamlit_pages.py`, `test_summary.py` |
| F04 | Thêm review | Chi tiết & review | Đã hoàn thành | `test_review_service.py` |
| F05 | Sửa review (chỉ review do người dùng thêm) | Chi tiết & review | Đã hoàn thành | `test_review_service.py` |
| F06 | Xoá mềm review (có hộp xác nhận) | Chi tiết & review | Đã hoàn thành | `test_review_service.py` |
| F07 | Hỏi về 1 SP (RAG có trích dẫn) | Chi tiết & review, Trợ lý | Đã hoàn thành (chất lượng mới do LLM chấm) | `test_grounded_qa.py` (17 test) |
| F08 | Tóm tắt khách quan ưu/nhược điểm | Chi tiết & review | Đang hoàn thiện (CHƯA ĐO chất lượng) | `test_summary.py` |
| F09 | Tìm SP bằng ảnh | Trợ lý | Đã hoàn thành (mới đo trên ảnh tổng hợp) | `test_agent.py` |
| F10 | Ảnh + câu hỏi → nhận SP rồi trả lời | Trợ lý | Đã hoàn thành | `test_agent.py` |
| F11 | Tìm SP bằng chữ có bộ lọc | Trợ lý | Đã hoàn thành | `test_agent.py`, `test_product_query.py` |
| F12 | So sánh 2–3 SP | Trợ lý | Đã hoàn thành | `test_agent.py`, `tests/integration/test_flows.py` |
| F13 | Trò chuyện / câu ngoài phạm vi qua Gemini | Trợ lý | Đã hoàn thành | `test_agent.py` (Gemini giả lập) |
| F14 | Hiểu tham chiếu "cái thứ 2", "đôi vừa tìm" | Trợ lý | Đã hoàn thành | `test_agent.py` |
| F15 | Kiểm SQLite ⇄ Chroma, sửa lệch, đồng bộ lại toàn bộ | Quản trị dữ liệu | Đã hoàn thành | `test_review_service.py`, `test_streamlit_pages.py` |
| F16 | Gợi ý "nên chọn cái nào" từ bảng so sánh | Chỉ có ở API `/compare` | Đã hoàn thành ở API, **không có trên app Streamlit** | `tests/integration/test_flows.py` |

## 2. Luồng chi tiết

### F04/F05/F06 – Thêm, sửa, xoá review (đồng bộ tức thì)

```mermaid
sequenceDiagram
    autonumber
    actor U as Người dùng
    participant P as product_detail.py
    participant S as ReviewService
    participant E as Embedder e5-small
    participant DB as SQLite
    participant C as Chroma
    participant B as BM25 + cache
    U->>P: điền form, bấm "Lưu review"
    P->>S: add_review(pid, tên, sao, nội dung)
    S->>S: _validate (tên 1–80, sao 1–5, nội dung 1–2000)
    S->>E: mã hoá review (NGOÀI giao dịch)
    S->>DB: BEGIN IMMEDIATE, INSERT, cập nhật has_reviews
    S->>C: upsert vector id = review_id
    alt Chroma lỗi
        S->>DB: ROLLBACK
        S-->>P: ReviewSyncError → hiện "❌ Đồng bộ vector thất bại…"
    else thành công
        S->>DB: COMMIT
        S->>B: dựng lại BM25 của SP, xoá cache trả lời + cache LLM của SP
        S->>S: ghi runtime/logs/review_ops.jsonl
        S-->>P: {review, timing_ms}
        P-->>U: "Đã thêm review u_… và đồng bộ chỉ mục: … ms"
    end
```

| Bước | Frontend | Backend | Database | Response |
|---|---|---|---|---|
| Thêm | Form "➕ Thêm review" (`st.form`, giới hạn 80/2000 ký tự) | `ReviewService.add_review` | INSERT `reviews` + UPDATE `products.has_reviews` + upsert Chroma | Thông báo thành công kèm thời gian từng bước |
| Sửa | Nút ✏️ **chỉ hiện với review `source = user`** | `update_review`: chỉ mã hoá lại khi nội dung đổi; đổi tên/sao thì chỉ cập nhật metadata | UPDATE `reviews` + upsert hoặc update metadata Chroma | Như trên |
| Xoá | Nút 🗑️ → hộp "Xoá review?" (`st.dialog`) → Xoá/Huỷ | `delete_review` | UPDATE `is_deleted=1` + delete vector | Như trên |

Trường hợp lỗi:

| Tình huống | Kết quả | Nguồn |
|---|---|---|
| Thiếu tên / sao không phải 1–5 / nội dung rỗng / quá dài | `ReviewValidationError`, hiện thông báo tiếng Việt, không ghi gì | `review_service.py` `_validate` |
| SP không tồn tại | "Không tìm thấy sản phẩm …" | `add_review` |
| Sửa review gốc Shopee | "Review gốc từ Shopee (ViMRHP) không được sửa nội dung, chỉ có thể xoá." | `update_review` |
| Sửa/xoá review đã xoá | "Review không tồn tại hoặc đã bị xoá." | `update_review`, `delete_review` |
| Chroma lỗi | Rollback SQLite, `ReviewSyncError` | `_apply` |
| COMMIT lỗi sau khi Chroma đã ghi | Khôi phục vector về bản chụp trước, `ReviewSyncError` | `_apply`, `_restore_vector` |

Độ trễ đo thật (30 lượt): thêm p50 58 ms / p95 67 ms; sửa 60,7 / 64,1 ms; xoá 21,5 / 24 ms (`results/crud/bench_crud.json`).

### F07 – Hỏi về một sản phẩm (RAG grounded)

```mermaid
flowchart TD
    A[Câu hỏi + product_id] --> B{SP tồn tại?}
    B -- không --> X1[Không tìm thấy SP · system]
    B -- có --> C{SP có review?}
    C -- không --> X2[NO_REVIEW_MSG: gợi ý thêm review · system]
    C -- có --> D{Có trong cache trả lời?}
    D -- có --> R0[Trả lời đã cache ~2,6 ms]
    D -- không --> E[Lấy top-5 review: BM25 theo SP + Chroma lọc product_id, ghép RRF k=60]
    E --> F{Mạch ngắt Gemini đang mở?}
    F -- mở --> H[Chế độ trích xuất: 2–3 câu review nguyên văn]
    F -- đóng --> G[Gemini flash-lite, temperature 0, prompt rag_grounded_v2]
    G -- lỗi/429 --> G2[Mở mạch: hết quota ngày 1 h · theo phút 60 s · lỗi khác 30 s] --> H
    G -- OK --> I[GUARD bằng code: bỏ câu không trích review_id hợp lệ]
    I --> J{Còn câu nào?}
    J -- không --> X3["Hiện chưa có review nào nói về …"]
    J -- có --> K[Câu trả lời + trích dẫn: Tên – ID – sao – trích đoạn]
    K --> L[Lưu cache trả lời]
```

Bằng chứng: `src/msa/rag/grounded.py` (`GroundedQA.answer`, `CircuitBreaker.record_failure`, `guard`, `format_citation`). Kết quả đo: từ chối đúng 0,967; trích dẫn hợp lệ sau guard 1,000; faithfulness 0,992 [LLM chấm] (`results/rag/`).

### F08 – Tóm tắt ưu/nhược điểm

Nút "✨ Tóm tắt khách quan…" → `GroundedQA.summarize(pid)`:
1. Chọn tối đa 24 review, cân bằng theo số sao (`balanced_reviews`).
2. Gọi Gemini 1 lần, yêu cầu trả JSON.
3. Code loại ý không có `review_id` hợp lệ hoặc có con số (`guard_summary`).
4. Hết quota thì trích nguyên văn review khen/chê (`extractive_summary`).

Thống kê sao (điểm trung bình, phân bố, % từ 4★) **tính bằng code**, không dùng AI (`review_stats`). Nếu review thay đổi sau khi tóm tắt, trang báo "Review đã thay đổi – bấm lại nút".

### F09/F10 – Tìm bằng ảnh và ảnh + câu hỏi

| Bước | Chi tiết | Nguồn |
|---|---|---|
| 1 | Khách đính kèm ảnh (jpg/jpeg/png/webp) vào ô chat | `app/views/chat.py` (`st.chat_input(accept_file=True)`) |
| 2 | Kiểm ảnh (`validate_image`); lỗi → thông báo tiếng Việt cụ thể | `src/msa/api/validation.py` |
| 3 | Mã hoá DINOv2-S (cache theo SHA-256 ảnh) → FAISS top-5 | `app/resources.py` `get_visual`; `src/msa/embed/cache.py` |
| 4 | top-1 < τ_v (0,5923) → "Mình chưa thấy sản phẩm nào đủ giống…" | `shop_agent.py` `NO_MATCH` |
| 5a | Không có câu hỏi → top-5 kèm độ giống | `_image` |
| 5b | Có câu hỏi và top-1 − top-2 ≥ δ (0,08) → gắn SP → chạy F07, câu trả lời mở đầu "Mình nhận ra sản phẩm **…**" | `_image` |
| 5c | Có câu hỏi nhưng chưa chắc → hiện top-3, lưu `pending_question`; khách bấm "Chọn" hoặc nói "cái thứ 2" → trả lời | `_image`, `choose` |

Hiệu chỉnh cổng: chỉ dùng τ_v thì precision gắn SP 0,710; dùng τ_v + δ thì 0,941 (`results/agent/visual_gate.json`, [Thật–tổng hợp]).

### F11–F13 – Chỉ có chữ

```mermaid
flowchart LR
    T[Tin nhắn chữ] --> L1{Luật từ khoá<br/>đủ tự tin?}
    L1 -- có --> RT[route]
    L1 -- không --> L2{LogisticRegression<br/>xác suất ≥ 0,6?}
    L2 -- có --> RT
    L2 -- không --> L3{Mạch Gemini đóng?}
    L3 -- có --> G{Gemini phân loại<br/>ra route hợp lệ?}
    G -- có --> RT
    G -- không / lỗi --> FB[Dự phòng: quyết định của luật<br/>hoặc nhãn LR cao nhất] --> RT
    L3 -- không --> FB
    CL[clarify]
    RT --> QA[qa → F07 với SP đang bàn]
    RT --> SE[search → PreciseSearcher top-8]
    RT --> CO[compare → bảng thuộc tính]
    RT --> GE[gemini_chitchat / gemini_ood]
    RT --> CL
```

| Route | Xử lý | Lỗi / trường hợp biên |
|---|---|---|
| `qa` | Tìm SP từ "cái thứ N" hoặc SP đang bàn → F07 | Chưa có SP → hỏi "Bạn đang hỏi về sản phẩm nào ạ?…" (`ASK_PRODUCT`) |
| `search` | Phân tích loại/màu/giới tính → lọc cứng; thiếu thì bổ sung SP cùng loại khác màu, gắn "gợi ý"; hiển thị nhãn khớp thay cho điểm | Câu có "dưới/trên/…k/triệu" → báo "chưa có giá" |
| `compare` | Lấy 2–3 SP từ tham chiếu / SP đang xem / 2 kết quả gần nhất; bảng từ dữ liệu, số review đọc trực tiếp từ SQLite | < 2 SP → hướng dẫn "so sánh cái thứ 1 và thứ 3" |
| `gemini_*` | Gọi Gemini (temperature 0,3, tối đa 300 token). Hậu kiểm bằng regex: nếu câu trả lời nêu giá/size/tồn kho/"cửa hàng có bán…" thì **thay toàn bộ** bằng câu an toàn `SAFE_REPLACEMENT` | Gemini hết quota/lỗi → "Phần trò chuyện tạm thời không khả dụng…" (`GEMINI_DOWN`) |
| `clarify` | Hỏi lại khách muốn gì | – |

Độ chính xác router: held-out 49 câu đạt 0,878 (chỉ luật) → 0,918 (luật + LR + Gemini), Gemini được gọi ở 16,3% tin (`results/agent/router_eval.md`).

### F15 – Quản trị dữ liệu

| Nút | Hàm | Tác dụng | Thời gian |
|---|---|---|---|
| Kiểm tra | `ReviewService.check` | So tập `review_id` active trong SQLite với tập id vector Chroma; báo thiếu/mồ côi | Nhanh |
| Sửa lệch nhanh | `repair` | Thêm vector còn thiếu, xoá vector mồ côi | Nhanh |
| Đồng bộ lại toàn bộ | `resync_all` | Mã hoá lại mọi review, dựng lại collection, xoá BM25 + cache | Khoảng 6 phút trên 2 luồng (theo `CLAUDE.md` cho `build_review_vectors.py`); thời gian riêng của nút: **CHUA XAC MINH** |

## 3. Xử lý lỗi chung của Agent

`ShopAgent.handle` bọc mọi xử lý trong `try/except`. Lỗi bất ngờ trả "Xin lỗi, hệ thống gặp lỗi khi xử lý yêu cầu này." với nhãn *Thông báo hệ thống*; chi tiết lỗi (tối đa 200 ký tự) nằm trong trường `error` và log. Bằng chứng: `src/msa/agent/shop_agent.py` hàm `handle`.

---
[← 06 CSDL](06_TAI_LIEU_CO_SO_DU_LIEU.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [08 – API](08_TAI_LIEU_API.md)
