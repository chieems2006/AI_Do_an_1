# 02 – Phân tích nghiệp vụ

[← 01 Tổng quan](01_TONG_QUAN_DU_AN.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [03 – Kiến trúc](03_KIEN_TRUC_HE_THONG.md)

## 1. Bài toán nghiệp vụ

Khách mua đồ thời trang online thường gặp 3 khó khăn:
1. Thấy món đồ ngoài đời hoặc trên mạng nhưng không biết tên để tìm.
2. Muốn biết "vải có dày không", "đi có êm không" nhưng phải đọc hàng trăm review.
3. Phân vân giữa 2–3 món tương tự.

MSA giải quyết bằng một trợ lý chat duy nhất. Trợ lý tự hiểu khách đang muốn gì (tìm bằng ảnh, hỏi về sản phẩm, tìm bằng chữ, so sánh hay chỉ trò chuyện) và chuyển sang đúng công cụ. Câu trả lời về sản phẩm **chỉ được lấy từ dữ liệu của cửa hàng**. Mỗi câu trả lời gắn nhãn nguồn để khách biết thông tin từ đâu ra.

## 2. Tác nhân và ca sử dụng

```mermaid
flowchart LR
    K((Khách mua sắm))
    N((Thành viên nhóm<br/>quản trị dữ liệu))
    G[[Gemini API<br/>dịch vụ ngoài]]
    subgraph MSA["Hệ thống MSA (app Streamlit)"]
        UC1[Xem cửa hàng / danh sách SP]
        UC2[Tìm SP bằng ảnh]
        UC3[Hỏi về 1 SP dựa trên review]
        UC4[Tìm SP bằng chữ có bộ lọc]
        UC5[So sánh 2–3 SP]
        UC6[Trò chuyện / câu ngoài phạm vi]
        UC7[Xem tóm tắt ưu–nhược điểm]
        UC8[Thêm / sửa / xoá review]
        UC9[Kiểm tra & đồng bộ lại SQLite ⇄ Chroma]
    end
    K --> UC1 & UC2 & UC3 & UC4 & UC5 & UC6 & UC7
    N --> UC8 & UC9
    UC3 -.sinh câu trả lời.-> G
    UC6 -.-> G
    UC7 -.-> G
```

Lưu ý: trong code **không có khái niệm vai trò**. Khách và thành viên nhóm dùng chung một giao diện, ai mở được trang cũng làm được mọi ca sử dụng, kể cả UC8 và UC9. Bằng chứng: không tìm thấy mã đăng nhập/phân quyền trong `app/` và `src/`; `CHAY_WEB.bat` ghi rõ "không có đăng nhập: ai vào được đều sửa được review".

## 3. Quy tắc nghiệp vụ (đã cài trong code)

| Mã | Quy tắc | Nơi cài đặt |
|---|---|---|
| BR-01 | Review do nhóm thêm **bắt buộc có tên người review** (1–80 ký tự), **số sao nguyên 1–5**, nội dung 1–2.000 ký tự | `src/msa/store/review_service.py` `_validate`, `MAX_AUTHOR=80`, `MAX_TEXT=2000`; ràng buộc `CHECK` trong `src/msa/store/db.py` |
| BR-02 | Review gốc từ Shopee (ViMRHP) **không được sửa nội dung**, chỉ được xoá mềm | `review_service.py` `update_review`: "Review gốc từ Shopee (ViMRHP) không được sửa nội dung, chỉ có thể xoá." |
| BR-03 | Xoá review là **xoá mềm** (`is_deleted=1`), không xoá vật lý | `review_service.py` `delete_review` |
| BR-04 | Review ViMRHP không có tên người viết → hiển thị "Khách hàng Shopee (ẩn danh)" | `src/msa/store/db.py` `ANON_SHOPEE` |
| BR-05 | Mỗi thao tác review phải được đồng bộ **ngay** vào kho vector, BM25 và xoá cache câu trả lời của SP đó; nếu đồng bộ lỗi thì huỷ toàn bộ thao tác | `review_service.py` `_apply` |
| BR-06 | Câu trả lời về SP **chỉ dựa trên review** của chính SP đó; mỗi câu phải trích `[review_id]` hợp lệ, câu không trích bị loại bỏ | `src/msa/rag/grounded.py` `guard` |
| BR-07 | Không có thông tin trong review → trả lời "Hiện chưa có review nào nói về …", không đoán | `grounded.py` `no_info_message` |
| BR-08 | SP chưa có review → thông báo hệ thống, gợi ý thêm review | `grounded.py` `answer` (nhánh `n_reviews == 0`) |
| BR-09 | Gemini hết quota/lỗi → chuyển chế độ **trích nguyên văn** 2–3 câu review, không dùng LLM | `grounded.py` `CircuitBreaker`, `extractive_answer` |
| BR-10 | Ảnh + câu hỏi: chỉ tự gắn SP khi độ giống top-1 ≥ τ_v (0,5923) **và** chênh lệch top-1 − top-2 ≥ δ (0,08); nếu không chắc thì hiện 3 lựa chọn cho khách chọn | `src/msa/agent/shop_agent.py` `_image`; `results/agent/visual_gate.json` |
| BR-11 | Ảnh có độ giống top-1 < τ_v → "chưa thấy SP giống", gợi ý mô tả bằng chữ | `shop_agent.py` `NO_MATCH` |
| BR-12 | Ảnh tải lên: chỉ JPG/PNG/WEBP, ≤ 5 MB, cạnh ngắn ≥ 32 px, ≤ 40 triệu điểm ảnh, tỉ lệ khung ≤ 8, không phải ảnh gần như một màu | `src/msa/api/validation.py` |
| BR-13 | Gemini **không được nêu giá/size/tồn kho** khi dữ liệu không có; câu trả lời của Gemini luôn gắn nhãn "Trả lời bởi Gemini" | `src/msa/agent/router.py` `STORE_FACT_PATTERNS`, `SAFE_REPLACEMENT`; `shop_agent.py` `LABEL_VI` |
| BR-14 | Chỉ gửi **văn bản** cho Gemini, không gửi ảnh | `CLAUDE.md` (Quy ước); `src/msa/llm_gateway.py` chỉ gửi `contents` dạng text |
| BR-15 | Hỏi lại khách (clarify) khi không hiểu ý | `router.py` `CLARIFY_TEXT` |
| BR-16 | Phạm vi kinh doanh từ 01/12/2026: trang sức, phụ kiện tóc, tất, khẩu trang được tính là **phụ kiện**; đồ lót, đồ ngủ, dù… vẫn ngoài phạm vi | `src/msa/store/scope.py`, `scripts/expand_scope.py`, `results/data/scope_expansion.json` |
| BR-17 | Tìm bằng chữ: lọc cứng theo loại cụ thể + màu + giới tính; thiếu kết quả thì chỉ bổ sung SP **cùng loại khác màu** và gắn nhãn "gợi ý" | `src/msa/api/product_query.py` `PreciseSearcher` |
| BR-18 | So sánh chỉ áp dụng 2–3 SP; bảng thuộc tính lấy từ dữ liệu, ô thiếu ghi "chưa có thông tin" | `src/msa/api/compare.py` |

## 4. Đặc điểm dữ liệu ảnh hưởng nghiệp vụ

| Đặc điểm | Hệ quả cho người dùng | Bằng chứng |
|---|---|---|
| Ảnh FPI chỉ 60×80 px | Tìm bằng ảnh kém hơn với ảnh độ phân giải cao: chỉ 87/135 SP đã có tìm đúng top-1 khi truy vấn bằng ảnh gốc cỡ lớn | `results/TONG_HOP_KET_QUA_APP.md` mục 1b |
| SP FPI **không có giá, size, mô tả** | Không lọc được theo giá; so sánh không có cột giá; agent tự nói "Dữ liệu cửa hàng chưa có giá" | `shop_agent.py` `_search` (biến `note`), `catalog_frame` đặt `price=None` |
| Review chỉ có ở 428 SP Shopee | Hỏi về chất lượng SP FPI → thông báo chưa có review | `grounded.py` `NO_REVIEW_MSG` |
| Dataset ViMRHP có giấy phép **CC BY-NC-ND 4.0** | Chỉ dùng phi thương mại, không phát hành lại bản đã chỉnh sửa | `README.md` mục 3 |
| License Fashion Product Images | **CHUA XAC MINH** (dự án tự ghi `[cần xác minh]`) | `README.md` mục 3 |

## 5. Nhãn nguồn câu trả lời (khách nhìn thấy)

| Nhãn hiển thị | Mã `label` | Khi nào |
|---|---|---|
| "Từ dữ liệu cửa hàng" | `store` | Kết quả tìm ảnh/chữ, so sánh, câu trả lời RAG dựa trên review |
| "Trả lời bởi Gemini" | `gemini` | Trò chuyện, câu ngoài phạm vi |
| "Thông báo hệ thống" | `system` | Lỗi, không tìm thấy, cần chọn SP, chưa có review, Gemini không khả dụng |

Nguồn: `src/msa/agent/shop_agent.py` (`LABEL_VI`, `_resp`).

## 6. Quyết định nghiệp vụ còn treo

`00_Chung/QUYET_DINH_CAN_CHOT.md` liệt kê các quyết định A–F và mâu thuẫn G1–G7 **chưa được nhóm ký**. Mục B (phạm vi trang sức/tất) đã được chủ dự án áp dụng phương án 1 ngày 01/12/2026 (`src/msa/store/scope.py`). Trạng thái ký các mục còn lại: **CHUA XAC MINH**, vì file chỉ thể hiện đề xuất.

---
[← 01 Tổng quan](01_TONG_QUAN_DU_AN.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [03 – Kiến trúc](03_KIEN_TRUC_HE_THONG.md)
