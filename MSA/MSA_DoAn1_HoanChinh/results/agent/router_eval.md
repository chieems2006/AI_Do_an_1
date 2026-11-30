# Router / phân loại ý định [Thật–tổng hợp] [Chưa người duyệt]

τ_intent chọn trên tập tuning: **0.6** (chọn τ_intent có accuracy cao nhất trên tập tuning (78); hoà → τ cao hơn (ít tin LR hơn)).

| Cấu hình | Tuning 78 – acc | Tuning – macro-F1 | **Held-out 49 – acc** | Held-out – macro-F1 | Tỉ lệ gọi LLM (held-out) |
|---|---|---|---|---|---|
| rules | 0,923 | 0,920 | **0,878** | 0,878 | 0,000 |
| lr | 0,833 | 0,814 | **0,714** | 0,698 | 0,000 |
| rules+lr | 0,936 | 0,932 | **0,878** | 0,878 | 0,000 |
| rules+lr+llm | 0,910 | 0,905 | **0,918** | 0,917 | 0,163 |

Quét τ_intent (rules+lr): τ=0.3: tuning 0,910 / held-out 0,837; τ=0.4: tuning 0,936 / held-out 0,878; τ=0.5: tuning 0,936 / held-out 0,878; τ=0.6: tuning 0,936 / held-out 0,878; τ=0.7: tuning 0,923 / held-out 0,878; τ=0.8: tuning 0,923 / held-out 0,878

Câu sẽ tới tầng LLM (rules+lr, τ chọn): tuning {'n': 15, 'rate': 0.1923}, held-out {'n': 8, 'rate': 0.1633}.

Confusion matrix – rules+lr+llm – tuning (hàng = nhãn đúng, cột = dự đoán):

| gold \ pred | visual | qa | search | compare | gemini_chitchat | gemini_ood | clarify |
|---|---|---|---|---|---|---|---|
| visual | 11 | 0 | 0 | 0 | 0 | 0 | 0 |
| qa | 0 | 15 | 0 | 0 | 0 | 0 | 0 |
| search | 0 | 0 | 12 | 0 | 0 | 1 | 0 |
| compare | 0 | 0 | 0 | 8 | 0 | 1 | 0 |
| gemini_chitchat | 0 | 0 | 0 | 0 | 8 | 3 | 0 |
| gemini_ood | 0 | 0 | 0 | 0 | 0 | 10 | 0 |
| clarify | 0 | 1 | 0 | 1 | 0 | 0 | 7 |

Confusion matrix – rules+lr+llm – heldout (hàng = nhãn đúng, cột = dự đoán):

| gold \ pred | visual | qa | search | compare | gemini_chitchat | gemini_ood | clarify |
|---|---|---|---|---|---|---|---|
| visual | 7 | 0 | 0 | 0 | 0 | 0 | 0 |
| qa | 0 | 7 | 0 | 0 | 0 | 0 | 0 |
| search | 0 | 0 | 7 | 0 | 0 | 0 | 0 |
| compare | 0 | 0 | 1 | 5 | 0 | 1 | 0 |
| gemini_chitchat | 0 | 0 | 0 | 0 | 7 | 0 | 0 |
| gemini_ood | 0 | 0 | 0 | 0 | 0 | 6 | 1 |
| clarify | 0 | 0 | 0 | 1 | 0 | 0 | 6 |

Tái lập: `python eval/eval_router.py --llm`
