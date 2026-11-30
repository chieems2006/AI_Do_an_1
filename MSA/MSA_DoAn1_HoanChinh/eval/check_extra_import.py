# repo: eval/check_extra_import.py
"""Kiểm tra sau khi nhập ảnh bổ sung: dùng chính ảnh trong thư mục nguồn làm truy vấn vào index hợp nhất.

- SP vừa thêm (status=add): top-1 phải là chính nó (kiểm đường ống ảnh extra: → index).
- SP đã có sẵn (status=skip): ảnh gốc độ phân giải cao vs vector dựng từ ảnh FPI 60×80 → đo lệch độ phân giải.
Ghim 2 lõi CPU. Dùng:  .venv/Scripts/python.exe eval/check_extra_import.py --src <thư mục>
→ results/data/extra_import_check.json  [Thật–tổng hợp: truy vấn là ảnh catalog, không phải ảnh khách chụp]
"""
import sys, json, psutil
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths; load_env_paths()
psutil.Process().cpu_affinity([0, 1])
import pandas as pd, numpy as np, faiss
from msa.embed.image_embedders import get_embedder, set_threads
from msa.paths import unified_index_dir, resolve_image
set_threads(2)
d = unified_index_dir(); idx = faiss.read_index(str(d / "index.faiss")); meta = pd.read_parquet(d / "meta.parquet")
log = pd.read_csv(ROOT / "results/data/extra_import.csv", dtype=str)
log = log[log.product_id.notna()]
import argparse; ap = argparse.ArgumentParser(); ap.add_argument("--src", required=True); src = Path(ap.parse_args().src)
E = get_embedder("dinov2_s").embed([str(src / f) for f in log.file], batch_size=16)
S, I = idx.search(np.ascontiguousarray(E.astype(np.float32)), 2)
log["top1"] = meta.product_id.values[I[:, 0]]; log["s1"] = S[:, 0]; log["s2"] = S[:, 1]
out = {}
for st, g in log.groupby("status"):
    out[st] = {"n": len(g), "top1_correct": int((g.top1 == g.product_id).sum()), "s1_median": round(float(g.s1.median()), 4)}
miss = log[log.top1 != log.product_id][["file", "product_id", "top1", "s1", "reason"]]
print(json.dumps(out, ensure_ascii=False)); print(miss.to_string())
print("extra resolve:", resolve_image("extra:" + log[log.status == "add"].product_id.iloc[0] + ".jpg").exists())
res = {"by_status": out, "misses": miss.assign(s1=miss.s1.round(4)).to_dict("records"), "index_items": int(idx.ntotal),
       "label": "[Thật–tổng hợp] truy vấn = ảnh gốc độ phân giải cao trong thư mục nhập",
       "command": "python eval/check_extra_import.py --src <thư mục>"}
(ROOT / "results/data/extra_import_check.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
