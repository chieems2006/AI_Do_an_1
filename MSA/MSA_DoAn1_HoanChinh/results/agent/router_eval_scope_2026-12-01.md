> **Đo lại 01/12/2026 sau khi mở phạm vi** (trang sức / phụ kiện tóc / tất / khẩu trang = phụ kiện, `msa.store.scope`) + chặn LR đổi câu chỉ-có-danh-từ-SP thành compare/qa. Chỉ cấu hình không LLM; tầng Gemini với prompt phạm vi mới: **CHƯA ĐO** (`python eval/eval_router.py --llm`, 2 lời gọi). Số cũ (trước thay đổi, có tầng Gemini): `router_eval.md`.

# Router / phân loại ý định [Thật–tổng hợp] [Chưa người duyệt]

τ_intent chọn trên tập tuning: **0.8** (chọn τ_intent có accuracy cao nhất trên tập tuning (78); hoà → τ cao hơn (ít tin LR hơn)).

| Cấu hình | Tuning 78 – acc | Tuning – macro-F1 | **Held-out 49 – acc** | Held-out – macro-F1 | Tỉ lệ gọi LLM (held-out) |
|---|---|---|---|---|---|
| rules | 0,962 | 0,959 | **0,878** | 0,876 | 0,000 |
| lr | 0,833 | 0,814 | **0,714** | 0,698 | 0,000 |
| rules+lr | 0,962 | 0,959 | **0,878** | 0,876 | 0,000 |

Quét τ_intent (rules+lr): τ=0.3: tuning 0,936 / held-out 0,837; τ=0.4: tuning 0,962 / held-out 0,878; τ=0.5: tuning 0,962 / held-out 0,878; τ=0.6: tuning 0,962 / held-out 0,878; τ=0.7: tuning 0,962 / held-out 0,878; τ=0.8: tuning 0,962 / held-out 0,878

Câu sẽ tới tầng LLM (rules+lr, τ chọn): tuning {'n': 17, 'rate': 0.2179}, held-out {'n': 11, 'rate': 0.2245}.

Confusion matrix – rules+lr – tuning (hàng = nhãn đúng, cột = dự đoán):

| gold \ pred | visual | qa | search | compare | gemini_chitchat | gemini_ood | clarify |
|---|---|---|---|---|---|---|---|
| visual | 11 | 0 | 0 | 0 | 0 | 0 | 0 |
| qa | 0 | 15 | 0 | 0 | 0 | 0 | 0 |
| search | 0 | 0 | 13 | 0 | 0 | 0 | 0 |
| compare | 0 | 0 | 0 | 9 | 0 | 0 | 0 |
| gemini_chitchat | 0 | 0 | 1 | 0 | 8 | 2 | 0 |
| gemini_ood | 0 | 0 | 0 | 0 | 0 | 10 | 0 |
| clarify | 0 | 0 | 0 | 0 | 0 | 0 | 9 |

Confusion matrix – rules+lr – heldout (hàng = nhãn đúng, cột = dự đoán):

| gold \ pred | visual | qa | search | compare | gemini_chitchat | gemini_ood | clarify |
|---|---|---|---|---|---|---|---|
| visual | 7 | 0 | 0 | 0 | 0 | 0 | 0 |
| qa | 0 | 7 | 0 | 0 | 0 | 0 | 0 |
| search | 0 | 0 | 7 | 0 | 0 | 0 | 0 |
| compare | 0 | 0 | 1 | 4 | 0 | 0 | 2 |
| gemini_chitchat | 0 | 0 | 0 | 0 | 6 | 0 | 1 |
| gemini_ood | 0 | 0 | 1 | 0 | 0 | 6 | 0 |
| clarify | 0 | 0 | 0 | 0 | 0 | 1 | 6 |

Tái lập: `python eval/eval_router.py`
