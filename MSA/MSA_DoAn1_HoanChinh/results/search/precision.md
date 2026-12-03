# Độ chính xác tìm sản phẩm bằng văn bản – trước / sau

[Thật–tổng hợp] truy vấn sinh từ mẫu câu, nhãn = metadata FPI (có nhiễu); chưa người duyệt. 159 truy vấn (4 câu người dùng báo lỗi), top-10, catalog 4593 SP. Lệnh: `python eval/eval_search_precision.py`.

| Hệ thống | P@10 | P@10 phần 'exact' | R@10 | Đúng LOẠI @10 | Trả 0 SP |
|---|---|---|---|---|---|
| Cũ (/chat trước đây) | 0,4903 | 0,4903 | 0,5737 | 0,4903 | 0,0 |
| Cũ + đa dạng hoá | 0,4903 | 0,4903 | 0,583 | 0,4903 | 0,0 |
| Mới – loại theo tiêu đề | 0,7909 | 0,8673 | 0,8956 | 0,8966 | 0,0 |
| Mới – tiêu đề + articleType (API) | 0,8219 | 0,9086 | 0,9254 | 0,9296 | 0,0 |

Loại suy từ tiêu đề so với articleType (n=4586): chứa đúng loại 0,9324, đúng 1 loại duy nhất 0,9156.

## Câu người dùng báo lỗi (top-3)

- **áo khoác màu xanh lá cây** – cũ: Just Natural Men Olive Jacket, Reid & Taylor Men Semi Formal Olive Blazer, Just Natural Men Military Shade Rain Jacket → mới: Just Natural Men Olive Jacket, Just Natural Men Military Shade Rain Jacket, ADIDAS Men Solid Blue Jacket (P@10 0,2 → 0,2)
- **quần jean nam** – cũ: ADIDAS Men Black Shorts, Nike Men Black Shorts, Nike Men Black Shorts → mới: French Connection Men Black Jeans, Flying Machine Men Blue Jeans, Denizen Men Black Jeans (P@10 0,3 → 1,0)
- **váy đỏ** – cũ: French Connection Women Red Dress, French Connection Women Red Dress, Tonga Women Printed Red Dress → mới: French Connection Women Red Dress, French Connection Women Red Dress, Tonga Women Printed Red Dress (P@10 0,6 → 0,6)
- **tìm giày** – cũ: Catwalk Women Black Sandals, Catwalk Women Black Heels, Catwalk Women Black Flats → mới: Catwalk Women Black Heels, Enroute Women Black Shoes, Lotto Men Black Shoes (P@10 1,0 → 1,0)