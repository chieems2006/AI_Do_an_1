# repo: src/msa/agent/intent_clf.py
"""Phân loại ý định nhiều tầng cho Agent của app (Module 3): luật → TF-IDF ký tự + LogisticRegression → LLM.

1. Có ảnh → visual (Gemini không nhận ảnh).
2. Luật từ khoá của Trung (`Router`, có dấu / không dấu / teencode + ngữ cảnh phiên). Nhận khi luật tự tin
   (conf ≥ τ của Router, lý do "luat").
3. TF-IDF char n-gram (2–5, trên văn bản đã chuẩn hoá) + LogisticRegression, huấn luyện trên
   `01_Trung/eval/eval_router_seed.jsonl` (bỏ câu có ảnh). Ngữ cảnh phiên đưa vào dạng token
   (`ctxcur` = đang xem 1 SP, `ctxlast` = có ≥ 2 kết quả vừa tìm). Nhận khi xác suất ≥ τ_intent.
4. Chỉ khi vẫn < τ_intent mới gọi LLM (Gemini, JSON). LLM lỗi / mạch mở / không có LLM → quyết định của luật
   (hỏi lại tối đa 1 lần, rồi chuyển Gemini).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import numpy as np

from msa.agent.router import ROUTES, RouteResult, Router
from msa.paths import ROUTER_PROTOS
from msa.textnorm import normalize

TEXT_ROUTES = [r for r in ROUTES if r != "visual"]
TAU_INTENT = 0.6
LLM_SYSTEM = (
    "Bạn là bộ phân loại ý định cho trợ lý mua sắm thời trang (giày dép, quần áo, mũ, phụ kiện: túi/balo/thắt lưng/kính, trang sức, phụ kiện tóc, tất/vớ, khẩu trang). "
    "Chọn ĐÚNG MỘT nhãn cho tin nhắn của khách:\n"
    "- qa: hỏi về một sản phẩm cụ thể đang bàn (chất liệu, size, độ bền, giao hàng, review...)\n"
    "- search: muốn tìm/xem sản phẩm theo loại, màu, giới tính, giá...\n"
    "- compare: so sánh 2-3 sản phẩm\n"
    "- gemini_chitchat: chào hỏi, cảm ơn, nói chuyện phiếm\n"
    "- gemini_ood: ngoài phạm vi cửa hàng (thời tiết, công nghệ, đồng hồ/mỹ phẩm/nước hoa, phong thuỷ, cách phối đồ chung...)\n"
    "- clarify: quá mơ hồ, không đủ thông tin để làm gì\n"
    'Trả về JSON: {"route": "<nhãn>", "confidence": <0..1>}'
)


def ctx_tokens(session: dict | None) -> str:
    s = session or {}
    toks = []
    if s.get("current_product_id"):
        toks.append("ctxcur")
    if len(s.get("last_results") or []) >= 2:
        toks.append("ctxlast")
    return " ".join(toks)


def load_seed(path: Path = ROUTER_PROTOS) -> list[dict]:
    rows = [json.loads(l) for l in Path(path).open(encoding="utf-8") if l.strip()]
    return [r for r in rows if r.get("text") and not r.get("has_image")]


def seed_session(r: dict) -> dict:
    s = {}
    if r.get("product_id"):
        s["current_product_id"] = r["product_id"]
    if r.get("session_last_results"):
        s["last_results"] = r["session_last_results"]
    return s


class LRIntentClassifier:
    """TF-IDF ký tự + LogisticRegression (huấn luyện lúc khởi tạo – tập seed nhỏ, < 1 s)."""

    def __init__(self, rows: list[dict] | None = None, C: float = 10.0):
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import make_pipeline

        rows = rows if rows is not None else load_seed()
        X = [self.featurize(r["text"], seed_session(r)) for r in rows]
        y = [r["route"] for r in rows]
        self.pipe = make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True),
                                  LogisticRegression(C=C, max_iter=5000, class_weight="balanced", random_state=42))
        self.pipe.fit(X, y)
        self.classes = list(self.pipe.classes_)
        self.n_train = len(rows)

    @staticmethod
    def featurize(text: str, session: dict | None) -> str:
        return f"{normalize(text)} {ctx_tokens(session)}".strip()

    def predict_proba(self, text: str, session: dict | None = None) -> dict[str, float]:
        p = self.pipe.predict_proba([self.featurize(text, session)])[0]
        return {c: float(v) for c, v in zip(self.classes, p)}


class IntentRouter:
    """Router nhiều tầng. `route()` trả dict: route, confidence, stage, needs_clarification, llm_called, detail."""

    def __init__(self, rules: Router | None = None, clf: LRIntentClassifier | None = None, llm: Any = None,
                 tau_intent: float = TAU_INTENT, breaker: Any = None, use_rules: bool = True, use_clf: bool = True):
        self.rules = rules or Router()
        self.clf = clf
        self.llm = llm
        self.tau = tau_intent
        self.breaker = breaker
        self.use_rules, self.use_clf = use_rules, use_clf

    def _finish(self, route: str, conf: float, stage: str, session: dict, **detail: Any) -> dict:
        if route == "clarify" and int(session.get("clarify_count", 0)) >= 1:
            # đã hỏi lại 1 lần: lấy nhãn tốt nhất không phải clarify, mặc định chuyển Gemini
            alt = detail.get("alt") or "gemini_ood"
            return {"route": alt, "confidence": conf, "stage": stage + "+da_hoi_lai", "needs_clarification": False,
                    "llm_called": detail.pop("llm_called", False), "detail": detail}
        return {"route": route, "confidence": round(float(conf), 3), "stage": stage,
                "needs_clarification": route == "clarify", "llm_called": detail.pop("llm_called", False),
                "detail": detail}

    def route(self, text: str | None, image: bytes | None = None, session: dict | None = None) -> dict:
        session = session or {}
        if image:
            return self._finish("visual", 0.95, "image", session)
        if not normalize(text):
            return self._finish("clarify", 0.0, "empty", session)
        rr: RouteResult | None = None
        if self.use_rules:
            rr = self.rules.route_obj(text, None, {**session, "clarify_count": 0})
            if rr.reason == "luat" and rr.confidence >= self.rules.tau:
                return self._finish(rr.route, rr.confidence, "rule", session, reason=rr.reason)
        probs = None
        if self.use_clf and self.clf is not None:
            probs = self.clf.predict_proba(text, session)
            best = max(probs, key=probs.get)
            alt = max((k for k in probs if k != "clarify"), key=probs.get)
            # Câu CHỈ có danh từ SP ("vòng tay", "tất cả giày nam"), không có tín hiệu so sánh/hỏi đáp nào: LR không được
            # đổi thành compare/qa chỉ vì phiên đang có kết quả trước (token ctxlast) – giữ quyết định search của luật.
            bare_noun = rr is not None and rr.reason == "chi_co_danh_tu_sp" and rr.route == "search"
            if bare_noun and best in ("compare", "qa") and rr.scores.get(best, 0.0) == 0.0:
                return self._finish("search", rr.confidence, "rule", session, reason="chi_co_danh_tu_sp+chan_lr")
            if probs[best] >= self.tau:
                return self._finish(best, probs[best], "lr", session, alt=alt,
                                    probs={k: round(v, 3) for k, v in probs.items()})
        llm_called = False
        if self.llm is not None and not (self.breaker and self.breaker.is_open()):
            llm_called = True
            got = self.llm_route(text, session)
            if got.get("route") in TEXT_ROUTES:
                return self._finish(got["route"], got.get("confidence", 0.5), "llm", session, llm_called=True,
                                    alt="gemini_ood")
            if self.breaker and got.get("error"):
                self.breaker.record_failure(str(got["error"]))
        # dự phòng: quyết định của luật (đã có cơ chế hỏi lại 1 lần), hoặc nhãn LR tốt nhất
        if rr is not None:
            r2 = self.rules.route_obj(text, None, session)
            return self._finish(r2.route, r2.confidence, "rule_fallback", session, reason=r2.reason,
                                llm_called=llm_called)
        best = max(probs, key=probs.get) if probs else "clarify"
        return self._finish(best, probs[best] if probs else 0.0, "lr_fallback", session, llm_called=llm_called)

    def llm_route(self, text: str, session: dict) -> dict:
        ctx = (f"Ngữ cảnh: {'đang xem 1 sản phẩm' if session.get('current_product_id') else 'chưa chọn sản phẩm'}; "
               f"{len(session.get('last_results') or [])} kết quả vừa tìm.")
        res = self.llm.generate(f"{ctx}\nTin nhắn: {text}", system=LLM_SYSTEM, json_mode=True, temperature=0.0,
                                max_output_tokens=60)
        if res.get("error"):
            return {"error": res["error"]}
        return parse_llm_route(res.get("answer", ""))


def parse_llm_route(ans: str) -> dict:
    try:
        d = json.loads(re.search(r"\{.*\}", ans, re.S).group(0))
        return {"route": str(d.get("route", "")).strip(), "confidence": float(d.get("confidence", 0.5))}
    except Exception:
        m = re.search(r"\b(" + "|".join(TEXT_ROUTES) + r")\b", ans or "")
        return {"route": m.group(1), "confidence": 0.5} if m else {"error": "parse"}
