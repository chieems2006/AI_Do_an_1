# 15 – Bảng thuật ngữ Anh – Việt

[← 14 Cẩm nang](14_CAM_NANG_CHO_CHU_DU_AN.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md)

Thuật ngữ riêng về độ đo và nhãn số liệu của dự án được định nghĩa chi tiết ở `00_Chung/THUAT_NGU.md`. Bảng dưới đây giải thích các từ xuất hiện trong bộ tài liệu này.

| Thuật ngữ | Tiếng Việt | Giải thích dễ hiểu | Ví dụ trong dự án |
|---|---|---|---|
| Agent | Tác tử / trợ lý điều phối | Chương trình tự quyết định gọi công cụ nào để đáp ứng yêu cầu | `ShopAgent` chọn tìm ảnh, hỏi đáp hay so sánh |
| API | Giao diện lập trình | "Cửa" để chương trình khác gửi yêu cầu và nhận kết quả qua mạng | FastAPI `/search/image` |
| AppTest | Kiểm thử ứng dụng Streamlit | Chạy trang web trong test mà không cần mở trình duyệt | `tests/app/test_streamlit_pages.py` |
| Authentication | Xác thực | Kiểm tra "bạn là ai" (đăng nhập) | Dự án chưa có |
| Authorization | Phân quyền | Kiểm tra "bạn được làm gì" | Dự án chưa có |
| BM25 | BM25 (xếp hạng theo từ khoá) | Cách chấm điểm đoạn văn theo số từ trùng với câu hỏi | Tìm review chứa "vải dày" |
| Cache | Bộ nhớ đệm | Lưu kết quả đã tính để lần sau trả ngay | Câu hỏi lặp lại trả trong 2,6 ms |
| Chunk | Đoạn | Một mẩu văn bản đem đi tìm kiếm; ở đây 1 review = 1 chunk | – |
| Circuit breaker | Bộ ngắt mạch | Khi dịch vụ ngoài lỗi liên tục thì tạm ngừng gọi một thời gian | Gemini hết quota → nghỉ 1 giờ |
| Citation | Trích dẫn | Ghi rõ câu trả lời lấy từ review nào | `[13596039315]` |
| Commit | Lưu phiên bản (git) | Chụp lại trạng thái mã nguồn vào lịch sử | 14 commit |
| CORS | Chia sẻ tài nguyên khác nguồn | Quy tắc trình duyệt cho phép trang ở domain khác gọi API | Chưa cấu hình |
| CRUD | Tạo – Đọc – Sửa – Xoá | 4 thao tác cơ bản với dữ liệu | CRUD review |
| Embedding | Véc-tơ biểu diễn | Dãy số mô tả "ý nghĩa" của ảnh/câu; hai thứ giống nhau có véc-tơ gần nhau | DINOv2-S: 384 số/ảnh |
| ERD | Sơ đồ thực thể – quan hệ | Hình vẽ các bảng và liên kết giữa chúng | [06](06_TAI_LIEU_CO_SO_DU_LIEU.md) |
| Extractive mode | Chế độ trích xuất | Không dùng AI viết lại, chỉ trích nguyên văn câu review | Khi Gemini lỗi |
| FAISS | Thư viện tìm véc-tơ của Meta | Tìm nhanh các véc-tơ gần nhất | Tìm ảnh giống |
| Faithfulness | Độ trung thực | Tỉ lệ ý trong câu trả lời có trong nguồn | 0,992 [LLM chấm] |
| Free tier | Gói miễn phí | Mức dùng không mất tiền, có giới hạn | Gemini 20 lời/ngày/model |
| Guard | Lớp bảo vệ | Đoạn code kiểm tra và loại bỏ câu trả lời không hợp lệ | Bỏ câu không có trích dẫn |
| Hallucination | Bịa / ảo giác | AI nói điều không có trong dữ liệu | – |
| Held-out | Tập giữ lại | Dữ liệu kiểm tra **không** được dùng khi chỉnh hệ thống, nên phản ánh khả năng thật | Router held-out 49 câu |
| Hit@K | Trúng trong K | Tỉ lệ câu hỏi có ít nhất 1 kết quả đúng trong K kết quả đầu | Hit@5 0,914 |
| HNSW | Đồ thị tìm kiếm nhanh | Cấu trúc giúp Chroma tìm véc-tơ gần nhanh (xấp xỉ) | Chroma cosine |
| Index | Chỉ mục | Cấu trúc giúp tìm nhanh, như mục lục sách | `ix_reviews_product`, index FAISS |
| Intent | Ý định | Điều khách muốn làm | qa, search, compare… |
| LAN | Mạng nội bộ | Các máy cùng mạng wifi/dây | `CHAY_WEB.bat lan` |
| Latency (p50/p95) | Độ trễ (trung vị/phân vị 95) | p50: một nửa số lần nhanh hơn mức này; p95: 95% số lần nhanh hơn | p95 ảnh 256 ms |
| LLM | Mô hình ngôn ngữ lớn | AI sinh văn bản | Gemini |
| LogisticRegression (LR) | Hồi quy logistic | Mô hình phân loại đơn giản, nhanh | Router tầng 2 |
| Migration | Di trú CSDL | Script thay đổi cấu trúc CSDL có kiểm soát phiên bản | Dự án chưa có |
| Mock | Giả lập | Thay dịch vụ thật bằng bản giả để test/demo | `MSA_LLM_MOCK=1` |
| Monolith | Ứng dụng nguyên khối | Mọi phần chạy trong một chương trình | App Streamlit |
| MRR | Thứ hạng nghịch đảo trung bình | Thưởng khi kết quả đúng nằm ở vị trí đầu | MRR@10 0,664 |
| ONNX | Định dạng mô hình chung | Cho phép chạy mô hình bằng engine khác để tăng tốc | Đã thử, không dùng |
| OOD (out-of-domain) | Ngoài phạm vi | Thứ không thuộc mặt hàng cửa hàng | Đồng hồ, mỹ phẩm |
| Precision@K | Độ chính xác tại K | Trong K kết quả, bao nhiêu % đúng | P@10 0,791 |
| Prompt | Lời nhắc | Văn bản hướng dẫn gửi cho LLM | `rag_grounded_v2.md` |
| Prompt injection | Chèn lệnh vào lời nhắc | Văn bản độc hại cố điều khiển LLM | Rủi ro qua nội dung review |
| Quota | Hạn mức | Số lần gọi tối đa được phép | 20/ngày |
| RAG | Sinh văn bản có truy xuất | Tìm tài liệu liên quan rồi cho AI trả lời **dựa trên** tài liệu đó | Hỏi đáp theo review |
| Rate limit | Giới hạn tốc độ | Số lần gọi tối đa mỗi phút | Gemini 5/phút |
| Recall@K | Độ phủ tại K | Tỉ lệ kết quả đúng được tìm thấy trong K kết quả đầu | – |
| Rollback | Hoàn tác | Huỷ toàn bộ thay đổi của một giao dịch | Chroma lỗi → rollback SQLite |
| Router | Bộ định tuyến | Phần quyết định gửi yêu cầu tới công cụ nào | `IntentRouter` |
| RRF | Ghép thứ hạng nghịch đảo | Cách trộn hai danh sách xếp hạng (từ khoá + véc-tơ) | k = 60 |
| Seed | Hạt giống ngẫu nhiên | Số cố định để kết quả ngẫu nhiên lặp lại được | seed 42 |
| Session | Phiên | Một lượt dùng của một người, có bộ nhớ riêng | Nhớ "cái thứ 2" |
| Soft delete | Xoá mềm | Đánh dấu là đã xoá thay vì xoá hẳn | `is_deleted = 1` |
| SQL Injection | Chèn SQL | Tấn công bằng cách nhét lệnh SQL vào ô nhập | Đã phòng bằng tham số `?` |
| SQLite | CSDL dạng file | CSDL nằm trong một file, không cần máy chủ | `data/msa.sqlite` |
| Streamlit | Khung web Python | Viết giao diện web hoàn toàn bằng Python | App chính |
| Technical debt | Nợ kỹ thuật | Chỗ làm tạm, sau này phải trả công sửa | [12](12_KIEM_TOAN_KY_THUAT.md) |
| Token | Đơn vị văn bản của LLM | Một mẩu từ; LLM tính phí/hạn mức theo token | – |
| Transaction | Giao dịch | Nhóm thao tác "hoặc tất cả cùng thành công, hoặc không gì cả" | `BEGIN IMMEDIATE … COMMIT` |
| Upsert | Thêm-hoặc-cập-nhật | Có rồi thì cập nhật, chưa có thì thêm | Chroma upsert theo review_id |
| Vector DB | CSDL véc-tơ | CSDL chuyên lưu và tìm embedding | ChromaDB |
| WAL | Nhật ký ghi trước | Chế độ SQLite cho phép đọc trong khi đang ghi | `PRAGMA journal_mode = WAL` |
| XSS | Chèn mã kịch bản | Tấn công chèn mã chạy trên trình duyệt người khác | Streamlit chặn HTML mặc định |
| τ_v (tau v) | Ngưỡng độ giống ảnh | Dưới ngưỡng này coi là "không thấy SP giống" | 0,5923 |
| δ (delta) | Khoảng cách tối thiểu | Chênh lệch top-1 và top-2 đủ lớn mới tự gắn SP | 0,08 |

---
[← 14 Cẩm nang](14_CAM_NANG_CHO_CHU_DU_AN.md) · [Mục lục](00_MUC_LUC_VA_HUONG_DAN.md)
