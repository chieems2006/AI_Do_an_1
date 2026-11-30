# repo: eval/measure_app_ram.py
"""Đo RAM của tiến trình server Streamlit THẬT (`streamlit run app/main.py`) sau khi nạp đủ model.

- Server ghim 2 lõi CPU (psutil), chỉ mở localhost; một trình duyệt Edge headless (profile tạm, giữ mở trong lúc đo) mở trang để
  Streamlit chạy script → `st.cache_resource` nạp e5-small + Chroma + DINOv2-S + FAISS + Agent (trang Trợ lý).
- Theo dõi RSS (server + tiến trình con) mỗi 2 s tới khi ổn định 12 s; ghi đỉnh. Ngưỡng yêu cầu: < 4 GB.
Dùng:  .venv/Scripts/python.exe eval/measure_app_ram.py   → results/latency/app_ram.json
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from msa.paths import load_env_paths  # noqa: E402
load_env_paths()

import psutil  # noqa: E402
import requests  # noqa: E402

from msa import paths  # noqa: E402

PORT = 8599
EDGE = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]


def tree_rss(p: psutil.Process) -> int:
    tot = 0
    for q in [p] + p.children(recursive=True):
        try:
            tot += q.memory_info().rss
        except psutil.Error:
            pass
    return tot


def main() -> None:
    env = {**os.environ, "PYTHONUTF8": "1", "HF_HUB_OFFLINE": "1", "MSA_REQUEST_LOG": str(Path(tempfile.mkdtemp()) / "r.jsonl")}
    srv = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "app/main.py", "--server.port", str(PORT),
                            "--server.headless", "true", "--server.address", "localhost"], cwd=ROOT, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    p = psutil.Process(srv.pid)
    p.cpu_affinity([0, 1])
    t0 = time.time()
    while time.time() - t0 < 60:
        try:
            if requests.get(f"http://localhost:{PORT}/_stcore/health", timeout=2).text == "ok":
                break
        except Exception:
            time.sleep(1)
    rss_idle = tree_rss(p)
    edge = next((e for e in EDGE if Path(e).exists()), None)
    prof = tempfile.mkdtemp(prefix="msa_edge_")
    br = subprocess.Popen([edge, "--headless=new", "--disable-gpu", f"--user-data-dir={prof}", "--no-first-run",
                           "--remote-debugging-port=0", f"http://localhost:{PORT}/"],  # giữ trình duyệt mở → websocket → script chạy
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) if edge else None
    samples, peak, stable_since, last = [], 0, None, 0
    t1 = time.time()
    while time.time() - t1 < 240:
        r = tree_rss(p)
        samples.append({"t_s": round(time.time() - t1, 1), "rss_mb": round(r / 2**20)})
        peak = max(peak, r)
        if r > rss_idle + 500 * 2**20 and abs(r - last) < 15 * 2**20:
            stable_since = stable_since or time.time()
            if time.time() - stable_since >= 12:
                break
        else:
            stable_since = None
        last = r
        time.sleep(2)
    loaded = tree_rss(p)
    for proc in (br, srv):
        if proc:
            try:
                for c in psutil.Process(proc.pid).children(recursive=True):
                    c.kill()
                proc.kill()
            except psutil.Error:
                pass
    shutil.rmtree(prof, ignore_errors=True)
    vm = psutil.virtual_memory()
    res = {"rss_idle_mb": round(rss_idle / 2**20), "rss_loaded_mb": round(loaded / 2**20),
           "rss_peak_mb": round(peak / 2**20), "limit_mb": 4096, "under_limit": peak < 4096 * 2**20,
           "loaded_detected": stable_since is not None, "seconds_to_stable": samples[-1]["t_s"] if samples else None,
           "machine_total_ram_gb": round(vm.total / 2**30, 1), "cpu_affinity": [0, 1], "browser": "Edge headless" if edge else None,
           "samples": samples[::3], "label": "[Thật–thật] tiến trình server streamlit run app/main.py",
           "note": "RSS sau khi trang Trợ lý nạp đủ tài nguyên; mỗi lượt xử lý tăng thêm ~70 MB đỉnh (results/latency/latency_final.json)",
           "command": "python eval/measure_app_ram.py"}
    out = paths.results_dir() / "latency"
    out.mkdir(parents=True, exist_ok=True)
    (out / "app_ram.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "samples"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
