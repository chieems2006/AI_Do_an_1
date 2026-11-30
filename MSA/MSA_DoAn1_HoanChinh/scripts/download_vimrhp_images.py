# repo: scripts/download_vimrhp_images.py
"""Tải ảnh đại diện (ProductImage[0]) của 428 SP ViMRHP (đã bỏ đồng hồ) về data/images/vimrhp/<product_id>.jpg.

- Ảnh được chuyển RGB, thu nhỏ cạnh dài ≤ 512 px, lưu JPEG q=90 (đủ cho embedder 224 px, tiết kiệm đĩa/RAM).
- Lỗi URL gốc → thử dạng `down-vn.img.susercontent.com/file/<hash>`; vẫn lỗi → ghi vào manifest, SP đó không có ảnh.
- Chạy lại chỉ tải ảnh còn thiếu. Manifest: data/images/vimrhp/_manifest.json; số liệu: results/data/vimrhp_images.json.

Dùng:  .venv/Scripts/python.exe scripts/download_vimrhp_images.py [--workers 4]
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()  # MSA_* trong .env (không đọc key)
import requests  # noqa: E402
from PIL import Image  # noqa: E402

from msa.paths import results_dir, vimrhp_images_dir  # noqa: E402
from msa.rag.data import VIMRHP_PATH  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (academic dataset image fetch)"}
MAX_SIDE = 512


def candidate_urls(url: str) -> list[str]:
    out = [url]
    h = url.rstrip("/").split("/")[-1].split(".")[0]
    if h:
        out.append(f"https://down-vn.img.susercontent.com/file/{h}")
    return out


def fetch_one(pid: str, urls: list[str], out_dir: Path, retries: int = 2) -> dict:
    dst = out_dir / f"{pid}.jpg"
    if dst.exists() and dst.stat().st_size > 0:
        return {"product_id": pid, "status": "exists", "file": dst.name}
    err = None
    for url in [c for u in urls[:1] for c in candidate_urls(u)]:
        for attempt in range(retries + 1):
            try:
                r = requests.get(url, headers=UA, timeout=20)
                if r.status_code != 200:
                    err = f"http {r.status_code}"
                    break
                im = Image.open(io.BytesIO(r.content)).convert("RGB")
                im.thumbnail((MAX_SIDE, MAX_SIDE))
                im.save(dst, "JPEG", quality=90)
                return {"product_id": pid, "status": "ok", "file": dst.name, "url": url, "size": im.size}
            except Exception as e:  # mạng chập chờn / ảnh hỏng
                err = f"{type(e).__name__}: {e}"[:200]
                time.sleep(1.0 + attempt)
    return {"product_id": pid, "status": "failed", "error": err, "urls": urls[:1]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    from msa.rag.data import EXCLUDED_SUBS

    out_dir = vimrhp_images_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = []
    with Path(VIMRHP_PATH).open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r.get("vimrhp_subcategory") in EXCLUDED_SUBS:
                continue
            jobs.append((r["product_id"], r.get("image_urls") or []))
    t0 = time.perf_counter()
    no_url = [{"product_id": p, "status": "no_url"} for p, u in jobs if not u]
    with ThreadPoolExecutor(a.workers) as ex:
        res = list(ex.map(lambda j: fetch_one(j[0], j[1], out_dir), [j for j in jobs if j[1]]))
    res += no_url
    (out_dir / "_manifest.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    from collections import Counter

    summary = {"n_products": len(jobs), "status": dict(Counter(r["status"] for r in res)),
               "n_with_image": sum(r["status"] in ("ok", "exists") for r in res),
               "failed": [r for r in res if r["status"] in ("failed", "no_url")],
               "elapsed_s": round(time.perf_counter() - t0, 1), "max_side_px": MAX_SIDE,
               "source": str(VIMRHP_PATH.name), "command": "python scripts/download_vimrhp_images.py"}
    rd = results_dir() / "data"
    rd.mkdir(parents=True, exist_ok=True)
    (rd / "vimrhp_images.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "failed"} | {"n_failed": len(summary["failed"])},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
