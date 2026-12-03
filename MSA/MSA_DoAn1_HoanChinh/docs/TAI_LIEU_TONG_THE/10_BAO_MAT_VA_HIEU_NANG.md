# 10 – Bảo mật và hiệu năng

[← 09 Cài đặt & vận hành](09_HUONG_DAN_CAI_DAT_VA_VAN_HANH.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [11 – Kiểm thử](11_KIEM_THU_VA_CHAT_LUONG.md)

## 1. Đánh giá bảo mật theo hạng mục

| Hạng mục | Hiện trạng | Mức rủi ro | Bằng chứng |
|---|---|---|---|
| **Xác thực (đăng nhập)** | **Không có** ở cả Streamlit lẫn FastAPI | Cao nếu mở LAN; thấp nếu chỉ chạy `localhost` | Không có mã auth; `CHAY_WEB.bat` ghi "không có đăng nhập: ai vào được đều sửa được review" |
| **Phân quyền** | Không có vai trò; ai mở trang đều xoá được mọi review, bấm "Đồng bộ lại toàn bộ" | Cao khi mở LAN | `app/views/product_detail.py`, `app/views/admin.py` |
| **MFA** | Không có (không có đăng nhập) | – | – |
| **Mặc định mạng** | Streamlit chỉ nghe `localhost:8501` | Tốt | `.streamlit/config.toml` |
| **Kiểm tra dữ liệu vào** | Review: tên 1–80, sao 1–5, nội dung 1–2.000 ký tự (Python + `CHECK` SQLite). Ảnh: định dạng, ≤ 5 MB, ≤ 40 MP (chống "decompression bomb"), tỉ lệ khung. API: Pydantic, `k` 1–50 | Tốt | `review_service.py`, `db.py`, `api/validation.py`, `api/main.py` |
| **SQL Injection** | Mọi giá trị người dùng truyền qua tham số `?`. Các chuỗi f-string trong SQL chỉ ghép **phần cố định** (danh sách `?`, cột lấy từ danh sách cứng, `ORDER BY` lấy từ dict trắng) | Thấp | `src/msa/store/catalog.py` (`ProductFilter.where`, `product_reviews`), `shop_agent.py` |
| **XSS** | Streamlit mặc định không render HTML; dự án **không** dùng `unsafe_allow_html`. Nội dung review/tin nhắn được đưa vào `st.markdown`/`st.write`, nên **định dạng Markdown** của người dùng (link, ảnh, chữ đậm) vẫn được hiển thị | Thấp–trung bình. Phạm vi lọc link của Streamlit: **CHUA XAC MINH** | `app/views/chat.py` dòng `st.markdown(m["text"])`, `product_detail.py` `st.write(r["text"])` |
| **CORS** | FastAPI không cấu hình CORS | Thấp (API chỉ cho Gradio cục bộ) | `src/msa/api/main.py` |
| **Rate limit** | Không giới hạn request **vào**. Chỉ giới hạn lời gọi **ra** Gemini (token bucket, mặc định 4/phút) | Trung bình: một người có thể làm cạn quota Gemini 20 lời/ngày | `llm_gateway.py` `TokenBucket`, `GEMINI_RPM` |
| **Bí mật (API key)** | Key nằm trong `.env` (bị `.gitignore` chặn); gửi qua header `x-goog-api-key`, không đặt trong URL; `_redact` che key trong log; `load_env_paths` chỉ nạp biến `MSA_*`/`HF_*`, không nạp key vào môi trường | Tốt | `D:\Do_an_1\.gitignore`, `src/msa/llm_gateway.py`, `src/msa/paths.py` |
| **Lưu trữ key** | `.env` là văn bản thường trên đĩa | Trung bình | – |
| **Prompt injection** | Nội dung review được đưa vào prompt Gemini. Guard chỉ giữ câu có trích `review_id` hợp lệ, nhưng **không lọc** chỉ thị độc hại nằm trong review | Trung bình (ai thêm review cũng có thể chèn chỉ thị) | `src/msa/rag/grounded.py` `build_prompt`, `guard` |
| **Gemini nói sai về cửa hàng** | Regex hậu kiểm thay câu trả lời nếu nêu giá/size/tồn kho/"có bán…" | Đã giảm thiểu | `router.py` `STORE_FACT_PATTERNS`, `shop_agent._gemini` |
| **Quyền riêng tư log** | `logs/requests.jsonl` lưu 200 ký tự đầu tin nhắn; phiên và ảnh chỉ lưu mã băm SHA-256 rút gọn; không lưu ảnh | Thấp–trung bình | `shop_agent.py` `_log` |
| **Khôi phục review bị xoá** | Xoá mềm nhưng **không có nút khôi phục** trên giao diện; muốn khôi phục phải sửa DB | Trung bình (xoá nhầm khi mở LAN) | Không có hàm khôi phục trong `review_service.py` |
| **Dữ liệu có giấy phép hạn chế** | ViMRHP CC BY-NC-ND 4.0 (phi thương mại, không phát hành bản sửa đổi) | Pháp lý khi thương mại hoá | `README.md` mục 3 |
| **Phụ thuộc** | Phiên bản được ghim; chưa có quét lỗ hổng (pip-audit…) | Chưa đánh giá | `requirements.txt` |

Khuyến nghị riêng: API key Gemini **từng được dán vào một cuộc trò chuyện với trợ lý AI** trong quá trình làm dự án. Nên tạo key mới trên Google AI Studio và xoá key cũ.

## 2. Hiệu năng đã đo (file nguồn trong `results/`)

Điều kiện đo: máy Windows 16 CPU, **ghim 2 lõi + torch 2 luồng** để giả lập máy đích; 30 lượt mỗi luồng sau 5 lượt khởi động; LLM được thay bằng LLM giả 0 ms để đo riêng pipeline (`results/latency/latency_final.json`).

| Luồng | p50 | p95 |
|---|---|---|
| Chỉ ảnh (top-5) | 238 ms | 256 ms |
| Ảnh + câu hỏi (gắn SP → RAG) | 286 ms | 327 ms |
| Hỏi đáp (retrieval + guard) | 52 ms | 65 ms |
| Tìm bằng chữ | 5 ms | 9 ms |
| So sánh | 5 ms | 6 ms |
| Phân loại ý định | 0,2 ms | 1,4 ms |
| Gemini thật (lời gọi đơn, n = 11) | 935 ms | 1.576 ms |
| Thêm / sửa / xoá review | 58 / 60,7 / 21,5 ms | 67 / 64,1 / 24 ms |

| Tài nguyên | Giá trị | File |
|---|---|---|
| RAM server Streamlit sau khi nạp đủ model | 1.819 MB | `results/latency/app_ram.json` |
| Đỉnh RAM khi đo 180 lượt | 1.846 MB | như trên |

Các tối ưu đã áp dụng (`results/opt/optimizations.md`):

| Tối ưu | Trước → Sau | Quyết định |
|---|---|---|
| Cache embedding theo hash ảnh | 267 ms → 0,04 ms (ảnh gửi lại) | Áp dụng |
| DINOv2-S thay FashionCLIP | RAM +817 MB → +257 MB; nạp 28 s → 7 s | Áp dụng |
| Router phân tầng | 684 ms & 100 lời gọi Gemini/100 tin → 0,3 ms & 16,3 lời gọi | Áp dụng |
| Cache câu trả lời QA | ~987 ms → 2,6 ms | Áp dụng |
| ONNX int8 | chậm hơn (267 so với 226 ms/ảnh), R@1 0,753 → 0,654 | Không áp dụng |

Chưa đo: 30 lượt Gemini thật cho mỗi luồng có LLM (do quota), và ảnh chụp ngoài đời (`results/TONG_HOP_KET_QUA_APP.md` mục 8).

## 3. Khả năng mở rộng

| Thành phần | Giới hạn hiện tại | Ghi chú |
|---|---|---|
| FAISS `IndexFlatIP` | Tìm kiếm vét cạn; 5.078 vector < 1 ms | Đủ tới vài chục nghìn SP; hàng triệu SP cần index xấp xỉ (IVF/HNSW) |
| SQLite | Một người ghi tại một thời điểm (`BEGIN IMMEDIATE`) + một `threading.Lock` trong `ReviewService` | Phù hợp nhóm nhỏ; không hợp nhiều người ghi đồng thời |
| Streamlit | Một tiến trình; model nạp 1 lần dùng chung mọi phiên | Không mở rộng ngang được nếu không tách backend |
| Catalog của Agent | `catalog_frame` chụp lúc khởi động; SP mới thêm vào DB cần **khởi động lại app** mới tìm/so sánh được (số review vẫn đọc trực tiếp) | `shop_agent.build_agent`, chú thích trong `_compare` |
| Gemini free tier | 5 lời/phút, 20 lời/ngày/model | Nút thắt lớn nhất khi demo đông người |

---
[← 09 Cài đặt & vận hành](09_HUONG_DAN_CAI_DAT_VA_VAN_HANH.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md) · Tiếp: [11 – Kiểm thử](11_KIEM_THU_VA_CHAT_LUONG.md)
