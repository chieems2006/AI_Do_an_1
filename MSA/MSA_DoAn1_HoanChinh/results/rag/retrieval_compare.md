# So sánh retrieval review cho RAG [Thật–tổng hợp] [Chưa người duyệt]

Kho 9317 review; 209 câu answerable (val 95, test 114); lọc theo product_id; CPU 2 luồng.

| Cấu hình | Hit@5 val | MRR@10 val | Hit@1 test | Hit@5 test | MRR@10 test | Hit@5 all | MRR@10 all | ms/truy vấn |
|---|---|---|---|---|---|---|---|---|
| bm25 | 0,863 | 0,541 | 0,623 | 0,895 | 0,737 | 0,880 | 0,648 | 0.13 |
| tfidf_char | 0,853 | 0,544 | 0,544 | 0,903 | 0,691 | 0,880 | 0,624 | 0.99 |
| dense_e5_small | 0,789 | 0,531 | 0,430 | 0,816 | 0,606 | 0,804 | 0,572 | 37.16 |
| hybrid_bm25_e5_small | 0,842 | 0,571 | 0,614 | 0,895 | 0,735 | 0,871 | 0,660 | 36.43 |
| dense_bkai_vi | 0,842 | 0,575 | 0,412 | 0,851 | 0,590 | 0,847 | 0,583 | 78.94 |
| hybrid_bm25_bkai_vi | 0,821 | 0,633 | 0,597 | 0,877 | 0,714 | 0,852 | 0,678 | 95.17 |

| Model | Chiều | ms/review (500) | Truy vấn p50 / p95 ms | Mã hoá toàn kho (s) | Tách từ |
|---|---|---|---|---|---|
| intfloat/multilingual-e5-small | 384 | 44.12 | 31.76 / 39.79 | 350.2 | không |
| bkai-foundation-models/vietnamese-bi-encoder | 768 | 123.88 | 88.97 / 108.67 | 891.2 | pyvi |

**Chọn:** `hybrid_bm25_e5_small` – quy tắc: hybrid có Hit@5 val cao nhất → MRR@10 val → mã hoá nhanh hơn.

Tái lập: `python eval/eval_retrieval.py`
