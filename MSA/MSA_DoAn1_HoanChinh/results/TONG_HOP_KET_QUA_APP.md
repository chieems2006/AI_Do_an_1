# Tổng hợp kết quả – App MSA (Streamlit + SQLite + Chroma + FAISS), 30/11/2026

Mọi số dưới đây có file kết quả trong `results/` và lệnh tái lập. Nhãn loại số liệu theo `00_Chung/THUAT_NGU.md`.
Máy đo: Windows, 16 CPU / 15,3 GB, **mọi phép đo hiệu năng ghim 2 lõi CPU + torch 2 luồng** (giả lập máy đích 2 CPU).
Dữ liệu: `shared_data v1` + catalog sau làm sạch (`03_clean.py`) + 428 ảnh ViMRHP tải về.

## 1. Dữ liệu (Giai đoạn 1) – [Thật–thật]

| Hạng mục | Số | File |
|---|---|---|
| SP FPI (sau làm sạch; giày 1.400 / quần áo 2.000 / phụ kiện 700 / mũ 285) | 4.385 | `results/data/catalog_build.json` |
| SP ViMRHP (bỏ đồng hồ; 67 SP `in_scope=0` theo QUYET_DINH mục B) | 428 | như trên |
| Review ViMRHP (author_name = "Khách hàng Shopee (ẩn danh)" – dataset không có tên) | 9.317 | như trên |
| Ảnh ViMRHP tải được | 428/428 | `results/data/vimrhp_images.json` |
| Vector ảnh trong index hợp nhất DINOv2-S (dùng lại 4.385 vector của Khoa) | 4.813 (trước khi nhập bổ sung) → **5.078** | `results/data/unified_index_dinov2_s.json` |
| Vector review Chroma (= review active SQLite) | 9.317 = 9.317 | `results/data/review_vectors_e5_small.json` |

### 1b. Nhập SP bổ sung từ thư mục ảnh (`dataset_quan_ao_mu_giay`, 400 ảnh, không kèm metadata) – [Thật–thật]

Ảnh là bản gốc độ phân giải cao của FPI. Metadata tra từ FPI gốc (44.072 SP): 89 ảnh tên file là id FPI (89/89 khớp cả
hash), 311 ảnh còn lại nhận id bằng pHash+dHash ảnh 60×80 (khoảng cách lớn nhất 6/128; 12 ca hoà điểm, 11 ca hai ứng viên
cùng metadata, 1 ca khác màu `giay_074` Brown/Maroon – FPI dùng chung một ảnh). Làm sạch theo đúng quy tắc 03_clean.py.

| Kết quả | Số |
|---|---|
| Thêm mới (áo 85 top + 5 outerwear + 1 dress, quần 85, giày 57 sneaker + 25 heel_flat + 7 leather_shoe) | **265** |
| Bỏ – đã có trong catalog (98/100 ảnh `mu/`) | 134 |
| Bỏ – trùng ảnh theo quy tắc drop_b của 03_clean | 1 |
| Catalog sau nhập: FPI 4.650 + ViMRHP 428 | 5.078 |

`results/data/extra_import.json` + `.csv` (lý do từng ảnh) · `python scripts/import_extra_images.py --src <thư mục>`
rồi `python scripts/build_unified_index.py --model dinov2_s --reuse-from data/indexes/unified_dinov2_s` (chỉ mã hoá 265 ảnh, 64 s, 2 luồng).

Kiểm tra bằng chính ảnh trong thư mục làm truy vấn (`results/data/extra_import_check.json` · `python eval/check_extra_import.py --src <thư mục>`)
[Thật–tổng hợp]: SP mới top-1 đúng **265/265**; SP đã có (vector dựng từ ảnh 60×80) chỉ **87/135** – ảnh độ phân giải cao
của cùng SP lệch miền so với ảnh 60×80 trong index (lỗi chủ yếu ở mũ: nhầm sang mũ cùng kiểu khác màu/logo).
Các số latency/RAM/cổng δ ở mục 4–6 đo TRƯỚC khi nhập (index 4.813); index tăng 265 × 384 float ≈ 0,4 MB.

## 2. CRUD review + đồng bộ (Giai đoạn 2) – [Thật–thật], 30 lượt/thao tác

| Thao tác | p50 | p95 |
|---|---|---|
| Thêm (mã hoá + SQLite + Chroma + BM25 + xoá cache) | 58,0 ms | 67,0 ms |
| Sửa nội dung | 60,7 ms | 64,1 ms |
| Xoá mềm | 21,5 ms | 24,0 ms |

Sau 90 thao tác SQLite ⇄ Chroma vẫn khớp. File: `results/crud/bench_crud.json` · `python scripts/bench_crud.py --n 30`.

## 3. Retrieval + RAG grounded (Giai đoạn 3, 5) – [Thật–tổng hợp] [Chưa người duyệt]

Chọn embedding (`results/rag/retrieval_compare.md`): **BM25 + e5-small (RRF)** theo quy tắc định trước (Hit@5 val);
BM25 một mình đã ngang hybrid ở Hit@5, embedding chỉ nhích MRR; bkai mã hoá chậm 2,8×.
Retriever của app (BM25 theo SP + Chroma): **Hit@5 0,914**, MRR@10 0,664 trên 209 câu (`results/rag/retrieval_runtime.json`).

Sinh câu trả lời (gemini-3.5-flash-lite, prompt v2, **theo lô 47 câu – 6 lời gọi**), guard bằng code như app.
Số chính trên **235 câu in_scope** (`results/rag/rag_eval_summary.json` · `python eval/eval_rag.py generate`):

| Độ đo (kiểm bằng code) | Giá trị |
|---|---|
| Retrieval Hit@5 (câu có đáp án) | 0,914 (160/175) |
| Refusal accuracy (câu không đáp án) | **0,967** (58/60) |
| False-refusal (câu có đáp án) | **0,006** (1/175) |
| Trích trúng review bằng chứng (câu đã trả lời) | 0,874 (152/174) |
| Mã review hợp lệ trong câu trả lời THÔ của LLM | 0,966 (448/464) |
| … trong đó mã thuộc câu hỏi KHÁC cùng lô (hệ quả của sinh theo lô) | 0,034 (16/464) |
| Câu trả lời bị guard cắt ≥ 1 câu/vế | 0,034 (8/235) |
| **Citation validity sau guard** | **1,000** (176/176) |

[LLM chấm] – giám khảo **gemini-3.5-flash** (khác model sinh), 50 câu (40 có trả lời + 10 từ chối, seed 42),
`results/rag/rag_llm_judge.json`: faithfulness trung bình **0,992**, 97,5% câu trả lời bám nguồn hoàn toàn,
answer relevance 1,96/2, 10/10 câu từ chối được coi là đúng. Giám khảo cùng họ Gemini có thể dễ dãi → **cần người chấm**:
`results/rag/human_rating_50.csv` (2 người điền) rồi `python eval/eval_rag.py agreement`. Hiện: **CHƯA ĐO**.

LLM phụ Ollama qwen2.5:1.5b (CPU, 30 câu): p50 10,9 s, 6,7% còn trích dẫn hợp lệ → **không bật** (`results/rag/bench_ollama.json`).

## 4. Router / Agent (Giai đoạn 4) – [Thật–tổng hợp] [Chưa người duyệt]

`results/agent/router_eval.md` · `python eval/eval_router.py --llm`

| Cấu hình | Tuning 78 (đã dùng chỉnh luật) | **Held-out 49** | Gọi LLM |
|---|---|---|---|
| Luật (router v1 Trung) | 0,923 | 0,878 | 0% |
| Luật + LR | 0,936 | 0,878 | 0% |
| Luật + LR + Gemini khi < τ (dùng trong app) | 0,910 | **0,918** | 16,3% |

Cổng "ảnh + câu hỏi" (`results/agent/visual_gate.json`): chỉ τ_v → precision gắn SP 0,710 (test); **τ_v + δ=0,08** →
0,941; ảnh Shopee gắn đúng 92,6%, ảnh không chắc → hiện top-3 cho khách chọn.

### 4b. Đa dạng hoá kết quả tìm bằng văn bản – [Thật–tổng hợp] (chưa có người đánh giá độ hài lòng)

Vấn đề: câu chung chung ("tìm giày") làm hàng nghìn SP gần hoà điểm TF-IDF → top-10 dồn về một cụm (API /chat: 10/10 giày nữ
đế bệt/sandal đen, 5 cái cùng tiêu đề "Catwalk Women Black Flats"). Sửa: `TextSearcher.search(..., diversify=True)` – chọn
tham lam trong nhóm điểm ≥ 0,8 × top, phạt cộng dồn khi trùng loại con / hãng / họ màu / giới tính / tiêu đề; bật ở `/chat`
(API) và Agent Streamlit, mặc định của `TextSearcher` không đổi (số đo cũ của Hoàng giữ nguyên).
`results/search/diversity.md` · `python eval/eval_search_diversity.py` (20 câu chung chung, top-10, trung bình):

| Catalog | Hãng khác nhau | Họ màu khác nhau | Giới tính | Tiêu đề trùng | Điểm TF-IDF giữ lại | Tiêu đề SP làm truy vấn Hit@1 / Hit@10 |
|---|---|---|---|---|---|---|
| API /chat (4.593 SP) | 5,1 → 8,2 | 1,9 → 4,35 | 1,4 → 2,0 | 3,3 → 0 | 0,977 | 0,877 → 0,877 / 1,000 → 0,993 |
| Streamlit (5.078 SP) | 5,3 → 8,0 | 2,05 → 4,0 | 1,45 → 2,0 | 2,55 → 0 | 0,976 | 0,903 → 0,903 / 1,000 → 0,997 |

Hit@10 giảm ở 2 + 1 truy vấn: SP có 6 SP khác trùng y tiêu đề (vd "Catwalk Women Black Flats") – top-10 vẫn có SP cùng
tiêu đề nhưng khác mã. Số loại con khác nhau chỉ tăng ít (1,1 → 1,4) vì phần lớn câu đã chỉ rõ loại ("giày thể thao", "áo khoác").

### 4c. Tìm chính xác theo loại cụ thể + màu + giới tính – [Thật–tổng hợp] [Chưa người duyệt]

Vấn đề: bộ lọc cũ chỉ hiểu NHÓM lớn ("áo khoác xanh lá" → 3 SP khớp rồi lấp bằng áo thun / kurta; "quần jean nam" → quần
short trước). Sửa: `msa.api.product_query.PreciseSearcher` – ~28 loại cụ thể (tiêu đề → articleType → sub_category),
lọc cứng loại + màu (ưu tiên màu ghi trong tiêu đề) + giới tính; thiếu thì CHỈ bổ sung SP cùng loại khác màu, gắn nhãn
"gợi ý" và nói rõ "chỉ có N …"; dùng ở `/chat` (API) và Agent + trang Cửa hàng (Streamlit).
`results/search/precision.md` · `python eval/eval_search_precision.py` – 159 truy vấn sinh từ mẫu câu (+4 câu người dùng
báo lỗi), nhãn = metadata FPI, top-10:

| Hệ thống | P@10 | P@10 phần khớp đúng | R@10 | Đúng LOẠI @10 |
|---|---|---|---|---|
| Cũ (/chat trước đây) | 0,490 | 0,490 | 0,574 | 0,490 |
| Mới – loại theo tiêu đề (như SP FPI trong SQLite) | 0,791 | 0,867 | 0,896 | 0,897 |
| Mới – tiêu đề + articleType (API) | 0,822 | 0,909 | 0,925 | 0,930 |

Hiển thị: UI không còn hiện điểm TF-IDF (chỉ dùng để xếp thứ tự trong nhóm đã lọc, thường 0,15–0,30, và thứ tự còn
qua bước "khớp đúng trước gợi ý" + đa dạng hoá nên dễ hiểu nhầm) mà hiện `match_labels`: "✓ áo khoác · ✓ xanh lá · ✓ nam"
hoặc "⚠ khác màu: đen"; tìm bằng ảnh vẫn hiện "tương đồng ảnh %" (cosine DINOv2).
Giới hạn: mẫu câu dùng cụm từ mà bộ phân tích biết (đo lọc / xếp, không đo độ phủ ngôn ngữ); metadata FPI có nhiễu
(vd "Rocia Women Black Flats" gắn Heels) nên số là cận dưới; P@10 bị chặn khi chỉ có < 10 SP đúng.

### 4d. Trang Cửa hàng + tóm tắt khách quan (Module 1 + 2)

Trang **Cửa hàng** (mặc định): 400 SP của bộ `dataset_quan_ao_mu_giay` (`scripts/tag_collection.py`, bảng `collections`).
Trang chi tiết: thống kê sao bằng CODE + `GroundedQA.summarize` (prompt `rag_grounded_v2.md` khối `summary_*`, v2.1):
≤ 24 review chọn cân bằng theo số sao → 1 lời gọi Gemini (JSON) → code bỏ ý không có review_id hợp lệ / câu có con số;
cache theo SP, tự xoá khi review đổi; hết quota → trích nguyên văn review khen / chê. Đã gọi thật 1 lần (SP 16 review,
1,25★): 4 ý, 0 ý bị bỏ, ~2,0 s. Chất lượng tóm tắt trên nhiều SP: **CHƯA ĐO** (cần người chấm).

### 4e. Mở phạm vi trang sức / phụ kiện tóc / tất / khẩu trang (01/12/2026) – [Thật–thật] / [Thật–tổng hợp]

Quyết định của chủ dự án (QUYET_DINH mục B, phương án 1). `results/data/scope_expansion.json` · `python scripts/expand_scope.py`:
53/67 SP ngoài phạm vi chuyển thành **phụ kiện** (trang sức 31, phụ kiện tóc 12, tất 7, khẩu trang 3; 1.226 review giờ
tìm / hỏi được); 14 SP vẫn ngoài (đồ lót, đồ ngủ, dù…). Router: bỏ luật đẩy trang sức/tất sang `gemini_ood`, thêm danh từ
SP + "phụ kiện"; chặn LR đổi câu chỉ-có-danh-từ-SP ("vòng tay") thành compare/qa khi phiên có kết quả trước.
Router (không LLM) – `results/agent/router_eval_scope_2026-12-01.md`: tuning 78 câu 0,923 → **0,962** (luật), 0,936 → 0,962
(luật + LR); held-out 49 câu 0,878 → 0,878. Tầng Gemini với prompt phạm vi mới: **CHƯA ĐO** (`python eval/eval_router.py --llm`).
Lưu ý: catalog của API `/chat` (UI Gradio) chỉ có 4.593 SP FPI → "bông tai" ở đó trả lời "Cửa hàng chưa có bông tai";
trang sức chỉ có trong app Streamlit (catalog SQLite).

## 5. Độ trễ từng luồng (Giai đoạn 5) – 30 lượt/luồng sau 5 lượt warm-up, 2 lõi CPU

`results/latency/latency_final.json` · `python eval/bench_latency.py --encoder torch --img-cache --tag final`
LLM được thay bằng LLM giả 0 ms → đây là độ trễ **pipeline của hệ thống**:

| Luồng | p50 | p95 |
|---|---|---|
| Chỉ ảnh (top-5) | 238 ms | 256 ms |
| Ảnh + câu hỏi (gắn SP → RAG) | 286 ms | 327 ms |
| QA (retrieval hybrid + guard) | 52 ms | 65 ms |
| Search (TF-IDF + bộ lọc) | 5 ms | 9 ms |
| Compare (bảng thuộc tính + số review sống) | 5 ms | 6 ms |
| Chitchat (router) | 0,2 ms | 1,4 ms |

Gemini thật (lời gọi đơn, 24 giờ qua): **n = 11**, p50 935 ms, p95 1.576 ms → luồng QA / chitchat / ảnh+câu hỏi
cộng thêm ~1 s khi gọi Gemini (trúng cache câu trả lời: 2,6 ms). **30 lượt Gemini thật mỗi luồng: CHƯA ĐO**
(free tier 20 lời gọi/ngày/model) – chạy dần theo ngày: `python eval/bench_latency.py --img-cache --real-llm --flows qa --n 15 --tag real_qa_day1`.

## 6. RAM

| Đo | RSS |
|---|---|
| **Server `streamlit run app/main.py` sau khi nạp đủ model** (e5 + Chroma + DINOv2-S + FAISS + Agent) | **1.819 MB** (< 4 GB ✓) |
| Tiến trình đo latency, đỉnh trong 180 lượt | 1.846 MB |

`results/latency/app_ram.json` · `python eval/measure_app_ram.py` (Edge headless mở trang để kích hoạt nạp).

## 7. Tối ưu cho 2 CPU / 7 GB – Trước / Sau / Δ

Chi tiết: `results/opt/optimizations.md`.

| Tối ưu | Trước | Sau | Δ | Quyết định |
|---|---|---|---|---|
| Encoder ảnh ONNX int8 | torch 226 ms/ảnh, R@1 FPI 0,753 | 267 ms/ảnh, R@1 0,654, RAM −200 MB | chậm hơn, kém hơn | **Không áp dụng** |
| Cache embedding theo hash ảnh | 267 ms | 0,04 ms (ảnh gửi lại) | −267 ms | Áp dụng |
| DINOv2-S thay FashionCLIP | RAM +817 MB, nạp 28 s | RAM +257 MB, nạp 7 s | −560 MB, −21 s | Áp dụng |
| Router phân tầng thay Gemini mọi tin | 684 ms, 100 lời gọi/100 tin | 0,3 ms cục bộ, 16,3 lời gọi/100 tin | −684 ms, −84 lời gọi | Áp dụng |
| Cache câu trả lời QA | 52 ms + Gemini ~935 ms | 2,6 ms | ≈ −984 ms | Áp dụng |

## 8. Việc còn thiếu (không ước lượng thay)

- **CHƯA ĐO**: 2 người chấm lại 50 câu RAG (`results/rag/human_rating_50.csv`); 30 lượt Gemini thật/luồng có LLM;
  ảnh khách chụp ngoài đời cho cổng δ và τ_v (hiện chỉ ảnh biến đổi tổng hợp); accuracy của Gemini-router trên held-out.
- Sinh câu trả lời khi đánh giá chạy THEO LÔ; app hỏi từng câu → số RAG có thể khác nhẹ khi hỏi từng câu.
- Nhãn eval_router / eval_qa chưa có người duyệt; một số "lỗi" router là bất đồng nhãn (trang sức – mục B).
