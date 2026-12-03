# Đa dạng hoá kết quả tìm bằng văn bản – trước / sau

[Thật–tổng hợp] truy vấn tự viết (generic) + tiêu đề SP làm truy vấn; chưa có người đánh giá độ hài lòng. Lệnh: `python eval/eval_search_diversity.py`. Top-10, trung bình trên 20 câu chung chung.

## Catalog `api_chat` (4593 SP)

| Chỉ số (top-10, TB 20 câu) | Trước | Sau |
|---|---|---|
| Số loại con khác nhau | 1,1 | 1,4 |
| Số hãng khác nhau | 5,1 | 8,2 |
| Số họ màu khác nhau | 1,9 | 4,35 |
| Số giới tính khác nhau | 1,4 | 2,0 |
| Số tiêu đề trùng | 3,3 | 0,0 |
| Tỉ lệ thuộc loại con đông nhất | 0,97 | 0,88 |

Điểm liên quan TF-IDF giữ lại: TB 0,9767, thấp nhất 0,9601.
Tiêu đề SP làm truy vấn (n=300): Hit@1 0,8767 → 0,8767; Hit@10 1,0 → 0,9933.

## Catalog `streamlit` (5078 SP)

| Chỉ số (top-10, TB 20 câu) | Trước | Sau |
|---|---|---|
| Số loại con khác nhau | 1,3 | 1,45 |
| Số hãng khác nhau | 5,3 | 8,0 |
| Số họ màu khác nhau | 2,05 | 4,05 |
| Số giới tính khác nhau | 1,45 | 2,05 |
| Số tiêu đề trùng | 2,55 | 0,0 |
| Tỉ lệ thuộc loại con đông nhất | 0,93 | 0,88 |

Điểm liên quan TF-IDF giữ lại: TB 0,9757, thấp nhất 0,9389.
Tiêu đề SP làm truy vấn (n=300): Hit@1 0,9033 → 0,9033; Hit@10 1,0 → 0,9967.
