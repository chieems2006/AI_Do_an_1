# repo: src/msa/rag/ollama_llm.py
"""LLM cục bộ tuỳ chọn qua Ollama (vd. qwen2.5:1.5b) – cùng giao diện `generate(prompt, system, **kw) -> dict`.

Không phải Gemini nên không đi qua LLMGateway. Mặc định TẮT; bật bằng MSA_LOCAL_LLM=ollama:<model>
chỉ khi số đo latency (eval/bench_ollama.py) chấp nhận được. Lỗi → trả error (không raise).
"""
from __future__ import annotations

import os
import time

import httpx


class OllamaLLM:
    def __init__(self, model: str = "qwen2.5:1.5b", host: str | None = None, timeout: float = 120.0,
                 num_thread: int = 2, num_gpu: int = 0):
        """num_gpu=0: ép chạy CPU như máy đích (Ollama tự đẩy lên GPU nếu có – số đo sẽ không đại diện)."""
        self.model = model
        self.name = f"ollama:{model}"
        self.host = host or os.environ.get("OLLAMA_HOST_URL", "http://localhost:11434")
        self.num_thread, self.num_gpu = num_thread, num_gpu
        self.client = httpx.Client(timeout=timeout)

    def generate(self, prompt: str, system: str | None = None, **kw) -> dict:
        t0 = time.perf_counter()
        msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        opts = {"temperature": kw.get("temperature", 0.0), "num_thread": self.num_thread, "num_gpu": self.num_gpu,
                "num_predict": int(kw.get("max_output_tokens", 400))}
        try:
            r = self.client.post(f"{self.host}/api/chat", json={"model": self.model, "messages": msgs,
                                                                 "stream": False, "options": opts})
            r.raise_for_status()
            d = r.json()
            return {"answer": (d.get("message") or {}).get("content", "").strip(), "source": "local", "cached": False,
                    "tokens_in": d.get("prompt_eval_count", 0), "tokens_out": d.get("eval_count", 0),
                    "tokens_thinking": 0, "latency_ms": (time.perf_counter() - t0) * 1000, "error": None,
                    "load_ms": (d.get("load_duration") or 0) / 1e6}
        except Exception as e:
            return {"answer": "", "source": "fallback", "cached": False, "tokens_in": 0, "tokens_out": 0,
                    "tokens_thinking": 0, "latency_ms": (time.perf_counter() - t0) * 1000,
                    "error": f"ollama: {type(e).__name__}: {str(e)[:150]}"}


def get_local_llm():
    """MSA_LOCAL_LLM=ollama:qwen2.5:1.5b → OllamaLLM; không đặt → None (tắt)."""
    spec = os.environ.get("MSA_LOCAL_LLM", "")
    if spec.startswith("ollama:"):
        return OllamaLLM(spec.split(":", 1)[1])
    return None
