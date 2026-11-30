# Tối ưu cho máy 2 CPU / 7 GB – Trước / Sau / Δ

Mỗi phép đo: tiến trình ghim 2 lõi CPU + 2 luồng; truy vấn ảnh = 488 ảnh test (FPI instance + Shopee tổng hợp). [Thật–tổng hợp]

## 1. Encoder ảnh: torch fp32 → ONNX Runtime int8 (KHÔNG áp dụng)

| Chỉ số | Trước: torch fp32 | ONNX fp32 | Sau: ONNX int8 | Δ (int8 − torch) |
|---|---|---|---|---|
| Mã hoá 1 ảnh p50 (ms) | 226,3 | 327,6 | 267,2 | +40,9 |
| RAM model tăng thêm (MB) | 257,4 | 115,7 | 57,1 | -200,3 |
| Thời gian nạp (s) | 7,18 | 0,40 | 0,37 | -6,81 |
| R@1 FPI instance | 0,753 | 0,753 | 0,654 | -0,100 |
| R@5 FPI instance | 0,844 | 0,844 | 0,788 | -0,056 |
| R@1 Shopee tổng hợp | 0,984 | 0,984 | 0,981 | -0,004 |
| Top-1 trùng torch | 1,000 | 1,000 | 0,895 | – |

Mã hoá lại cả catalog bằng int8 (onnx_int8_reindex, 816,8 s) chỉ đưa R@1 FPI lên 0,671. **Kết luận:** trên CPU này torch (oneDNN) nhanh hơn ORT; int8 chỉ tiết kiệm RAM nhưng giảm chất lượng → giữ torch fp32, để tuỳ chọn `MSA_VISUAL_ENCODER=onnx_int8` cho máy khác.

## 2. Cache embedding theo hash ảnh (ÁP DỤNG)

| Chỉ số | Trước (không cache) | Sau (gửi lại cùng ảnh) | Δ |
|---|---|---|---|
| Mã hoá ảnh p50 (ms) | 267,3 | 0,040 | -267,2 |

Chỉ có lợi khi ảnh lặp lại (khách gửi lại ảnh, hỏi tiếp); ảnh mới vẫn tốn như cũ. LRU 512 ảnh × 384 chiều ≈ 0,8 MB.

## 3. Chọn model ảnh: DINOv2-S thay vì FashionCLIP (ÁP DỤNG – xác nhận bằng số đo)

| Chỉ số | FashionCLIP | DINOv2-S | Δ |
|---|---|---|---|
| RAM model tăng thêm (MB) | 816,9 | 257,4 | -559,5 |
| Thời gian nạp (s) | 28,25 | 7,18 | -21,07 |
| Mã hoá 1 ảnh p50 (ms) | 237,3 | 226,3 | -11,0 |

Chất lượng: Bảng F (01_Trung/results/weighted_scoring.md) xếp DINOv2-S hạng 1; FashionCLIP không đo lại trên index hợp nhất.

## 4. Router: Gemini cho mọi tin nhắn → luật + LR, Gemini chỉ khi chưa chắc (ÁP DỤNG)

| Chỉ số | Trước: Gemini router | Sau: phân tầng | Δ |
|---|---|---|---|
| Latency p50 (ms) | 684,0 | 0,31 (cục bộ) | -683,7 |
| Lời gọi LLM / 100 tin nhắn | 100 | 16,3 (held-out) | -83,7 |
| Accuracy trên đúng 14 câu Đạt đo | 0,857 | 0,929 (chưa cần LLM; 2/14 sẽ gọi LLM) | +0,072 |
| Accuracy held-out 49 | CHƯA ĐO (Đạt chỉ đo 14 câu) | 0,918 | – |

Câu chưa chắc (~16%) vẫn gọi Gemini: cộng thêm ~1 lời gọi (p50 Gemini thật bên dưới). **Lưu ý thiên lệch:** 14 câu của Đạt lấy từ eval_router (78) – tập ĐÃ dùng để chỉnh luật của Trung – nên dòng accuracy 14 câu có lợi cho luật; số khách quan hơn là held-out 49.

## 5. Cache câu trả lời QA theo (product_id, câu hỏi chuẩn hoá) (ÁP DỤNG từ Giai đoạn 2–3)

| Chỉ số | Trước: trượt cache | Sau: trúng cache | Δ |
|---|---|---|---|
| QA p50 (ms) | 52,5 + Gemini 935,1 (n=11) | 2,80 | ≈ −985 |

Cache bị xoá theo SP khi review của SP thay đổi (Giai đoạn 2) → không trả câu trả lời cũ.

Tái lập: `python eval/report_optimizations.py` (+ `python eval/bench_visual_opt.py`, `python eval/bench_latency.py ...`)
