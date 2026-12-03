# repo: src/msa/agent/shop_agent.py
"""Module 3 – Agent của app: nhận text / ảnh / cả hai + bộ nhớ phiên → chọn luồng → trả response có nhãn nguồn.

Luật:
 1. Chỉ có ảnh → visual search top-5 kèm điểm (top-1 < τ_v → không thấy SP giống).
 2. Ảnh + câu hỏi → visual top-k; gắn product_id nếu top1 ≥ τ_v VÀ top1−top2 ≥ δ (results/agent/visual_gate.json)
    rồi chuyển RAG; không chắc → hiện top-3, nhớ câu hỏi, khách chọn ("cái thứ 2" / bấm nút) rồi mới trả lời.
    Câu kèm ảnh mà không phải câu hỏi về SP (vd "tìm mẫu giống") → visual search như (1).
 3. Chỉ có text → IntentRouter (luật → LR → LLM khi < τ_intent): qa / search / compare / gemini_* / clarify.
Nhãn nguồn: label ∈ {store: "Từ dữ liệu cửa hàng", gemini: "Trả lời bởi Gemini", system: "Thông báo hệ thống"}.
Mỗi lượt ghi 1 dòng JSON vào logs/requests.jsonl (không ghi ảnh, không ghi key).
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from msa.agent.router import CLARIFY_TEXT, GEMINI_SYSTEM_PROMPT, SAFE_REPLACEMENT, find_store_facts
from msa.agent.session_memory import resolve_compare_refs, resolve_product_ref
from msa.textnorm import normalize

LABEL_VI = {"store": "Từ dữ liệu cửa hàng", "gemini": "Trả lời bởi Gemini", "system": "Thông báo hệ thống"}
NO_MATCH = ("Mình chưa thấy sản phẩm nào đủ giống ảnh bạn gửi trong cửa hàng. Bạn mô tả bằng chữ (loại, màu, kiểu dáng) "
            "để mình tìm giúp nhé.")
ASK_PRODUCT = ("Bạn đang hỏi về sản phẩm nào ạ? Hãy gửi ảnh sản phẩm, tìm sản phẩm trước (vd 'tìm giày sneaker trắng') "
               "rồi nói 'cái thứ 2', hoặc mở trang chi tiết sản phẩm.")
GEMINI_DOWN = "Phần trò chuyện tạm thời không khả dụng. Bạn có thể tìm sản phẩm hoặc hỏi về một sản phẩm cụ thể nhé."
QUESTION_RE = re.compile(r"\?|\b(khong|ko|k|chua|sao|the nao|ntn|bao nhieu|co .* (khong|ko|k)|nhu nao|ra sao)\s*$|"
                         r"\b(chat lieu|vai|size|em chan|ben|phai mau|co gian|day|mong|giao hang|danh gia|review)\b")


def catalog_frame(con) -> pd.DataFrame:
    """Catalog SQLite → DataFrame theo schema 5.1 để dùng lại TextSearcher / compare_products của Hoàng."""
    rows = [dict(r) for r in con.execute(
        "SELECT p.*, (SELECT COUNT(*) FROM reviews r WHERE r.product_id=p.product_id AND r.is_deleted=0) AS n_rev, "
        "(SELECT ROUND(AVG(rating),2) FROM reviews r WHERE r.product_id=p.product_id AND r.is_deleted=0) AS avg_rating "
        "FROM products p")]
    df = pd.DataFrame(rows)
    df["colors"] = [[c] if c and c not in ("unknown", "multi") else [] for c in df.color]
    df["sizes"] = [[] for _ in range(len(df))]
    df["specs"] = [{} for _ in range(len(df))]
    df["price"], df["currency"], df["description"] = None, None, None
    df["category"] = df.vimrhp_subcategory.fillna("")
    df["image_paths"] = [[p] if p else [] for p in df.image_path]
    df["rating"] = df.avg_rating
    df["rating_count"] = df.n_rev.where(df.n_rev > 0, None)
    df["size_system"] = "none"
    return df


class ShopAgent:
    def __init__(self, router: Any, get_con: Callable[[], Any], visual: Any = None, gate: dict | None = None,
                 qa: Any = None, searcher: Any = None, catalog: pd.DataFrame | None = None, llm: Any = None,
                 breaker: Any = None, log_path: str | Path | None = None):
        self.router, self.get_con, self.visual, self.qa = router, get_con, visual, qa
        self.searcher, self.catalog, self.llm, self.breaker = searcher, catalog, llm, breaker
        self.gate = gate or {}
        self.log_path = Path(log_path) if log_path else None

    # ------------------------------------------------------------------ tiện ích
    @property
    def tau_v(self) -> float:
        return float(self.gate.get("tau_v", getattr(self.visual, "tau_v", 0.25)))

    @property
    def delta(self) -> float | None:
        return self.gate.get("delta")

    def _resp(self, route: str, label: str, answer: str, **kw: Any) -> dict:
        r = {"route": route, "label": label, "label_vi": LABEL_VI[label],
             "source": {"store": "internal", "gemini": "gemini", "system": "fallback"}[label], "answer": answer,
             "items": [], "citations": [], "confidence": 0.0, "request_id": uuid.uuid4().hex}
        r.update(kw)
        return r

    def _items(self, hits: list[dict], with_score: bool = True) -> list[dict]:
        ids = [h["product_id"] for h in hits]
        rows = {r["product_id"]: dict(r) for r in self.get_con().execute(
            f"SELECT p.*, (SELECT COUNT(*) FROM reviews r WHERE r.product_id=p.product_id AND r.is_deleted=0) AS n_reviews "
            f"FROM products p WHERE product_id IN ({','.join('?' * len(ids))})", ids)} if ids else {}
        out = []
        for h in hits:
            p = rows.get(h["product_id"])
            if p:
                out.append({**{k: p[k] for k in ("product_id", "title", "product_type", "sub_category", "color",
                                                 "source", "image_path", "n_reviews", "in_scope")},
                            **({"score": round(float(h["score"]), 4)} if with_score and "score" in h else {})})
        return out

    # ------------------------------------------------------------------ lượt hội thoại
    def handle(self, text: str | None = None, image: bytes | None = None, session: dict | None = None,
               session_id: str = "") -> dict:
        t0 = time.perf_counter()
        session = session if session is not None else {}
        text = (text or "").strip()
        timings: dict[str, float] = {}
        intent = None
        try:
            if image is not None:
                resp = self._image(text, image, session, timings)
            elif session.get("pending_question") and resolve_product_ref(text, session):
                pid = resolve_product_ref(text, session)
                resp = self.choose(pid, session)
            else:
                t = time.perf_counter()
                intent = self.router.route(text, None, session)
                timings["router_ms"] = round((time.perf_counter() - t) * 1000, 2)
                resp = self._text(intent["route"], text, session, timings)
                resp["confidence"] = intent["confidence"]
                resp["stage"] = intent["stage"]
        except Exception as e:  # không để lỗi nội bộ làm sập UI
            resp = self._resp("error", "system", "Xin lỗi, hệ thống gặp lỗi khi xử lý yêu cầu này.",
                              error=f"{type(e).__name__}: {str(e)[:200]}")
        if resp["route"] != "clarify":
            session["clarify_count"] = 0
        resp["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        resp["timings"] = timings
        hist = session.setdefault("history", [])
        hist.append({"user": text, "image": image is not None, "route": resp["route"]})
        del hist[:-20]
        self._log(resp, text, image, session_id, intent)
        return resp

    # ------------------------------------------------------------------ ảnh
    def _image(self, text: str, image: bytes, session: dict, timings: dict) -> dict:
        if self.visual is None:
            return self._resp("visual", "system", "Tìm bằng ảnh chưa sẵn sàng (chưa nạp index ảnh).")
        from msa.api.validation import validate_image

        chk = validate_image(image)
        if not chk.ok:
            return self._resp("visual", "system", chk.message, error=chk.code)
        t = time.perf_counter()
        hits = self.visual.search(image, k=5)
        timings["visual_ms"] = round((time.perf_counter() - t) * 1000, 2)
        top1 = hits[0]["score"] if hits else 0.0
        gap = (hits[0]["score"] - hits[1]["score"]) if len(hits) > 1 else top1
        gate = {"top1": round(top1, 4), "gap": round(gap, 4), "tau_v": self.tau_v, "delta": self.delta}
        if not hits or top1 < self.tau_v:
            return self._resp("visual", "system", NO_MATCH, confidence=round(top1, 4), gate=gate)
        is_question = bool(text) and (bool(QUESTION_RE.search(normalize(text)) or "?" in text)
                                      or self.router.rules.route_obj(text, None, {}).route == "qa")
        if not is_question:
            items = self._items(hits)
            session["last_results"] = [i["product_id"] for i in items]
            session.pop("pending_question", None)
            return self._resp("visual", "store", f"Đây là {len(items)} sản phẩm giống ảnh của bạn nhất (điểm = độ giống cosine).",
                              items=items, confidence=round(top1, 4), gate=gate)
        sure = self.delta is not None and gap >= self.delta
        gate["bound"] = sure
        if sure:
            pid = hits[0]["product_id"]
            session["current_product_id"] = pid
            session["last_results"] = [h["product_id"] for h in hits]
            session.pop("pending_question", None)
            t = time.perf_counter()
            r = self._qa(text, pid, session)
            timings["qa_ms"] = round((time.perf_counter() - t) * 1000, 2)
            title = r["items"][0]["title"] if r.get("items") else pid
            r["answer"] = f"Mình nhận ra sản phẩm **{title}** (độ giống {top1:.2f}).\n\n" + r["answer"]
            r.update(route="visual+qa", gate=gate, confidence=round(top1, 4), items=self._items(hits[:1]))
            return r
        items = self._items(hits[:3])
        session["last_results"] = [i["product_id"] for i in items]
        session["pending_question"] = text
        lines = "\n".join(f"{i + 1}. {it['title']} (độ giống {it['score']:.2f})" for i, it in enumerate(items))
        return self._resp("visual", "system",
                          "Mình chưa chắc ảnh là sản phẩm nào trong 3 sản phẩm dưới đây. Bạn chọn đúng sản phẩm "
                          f"(bấm nút hoặc nói 'cái thứ 2') để mình trả lời câu hỏi “{text}” nhé:\n{lines}",
                          items=items, needs_choice=True, confidence=round(top1, 4), gate=gate)

    def choose(self, product_id: str, session: dict) -> dict:
        """Khách chọn 1 SP trong top-3 → trả lời câu hỏi đang chờ."""
        q = session.pop("pending_question", None)
        session["current_product_id"] = product_id
        if not q:
            return self._resp("qa", "system", "Đã chọn sản phẩm. Bạn muốn hỏi gì về sản phẩm này?",
                              items=self._items([{"product_id": product_id}], with_score=False))
        r = self._qa(q, product_id, session)
        r["route"] = "visual+qa"
        return r

    # ------------------------------------------------------------------ text
    def _text(self, route: str, text: str, session: dict, timings: dict) -> dict:
        t = time.perf_counter()
        if route == "qa":
            pid = resolve_product_ref(text, session) or session.get("current_product_id")
            r = self._qa(text, pid, session) if pid else self._resp("qa", "system", ASK_PRODUCT)
        elif route == "search":
            r = self._search(text, session)
        elif route == "compare":
            r = self._compare(text, session)
        elif route.startswith("gemini_"):
            r = self._gemini(route, text)
        else:  # clarify
            session["clarify_count"] = int(session.get("clarify_count", 0)) + 1
            r = self._resp("clarify", "system", CLARIFY_TEXT)
        timings[f"{route}_ms"] = round((time.perf_counter() - t) * 1000, 2)
        return r

    def _qa(self, question: str, pid: str, session: dict) -> dict:
        out = self.qa.answer(question, pid)
        session["current_product_id"] = pid
        label = out.get("label", "store")
        r = self._resp("qa", label, out["answer"], citations=out.get("citations", []),
                       items=self._items([{"product_id": pid}], with_score=False), product_id=pid,
                       qa_mode=out.get("mode"), refused=out.get("refused"), cached=out.get("cached", False),
                       llm=out.get("llm"), guard={k: v for k, v in (out.get("guard") or {}).items()
                                                  if k in ("kept", "dropped", "no_info")})
        return r

    def _search(self, text: str, session: dict) -> dict:
        from msa.api.product_query import describe

        # lọc cứng loại cụ thể + màu + giới tính (PreciseSearcher); thiếu → chỉ bổ sung SP cùng loại khác màu
        hits, info = self.searcher.search_with_info(text, k=8)
        items = self._items(hits)
        by = {h["product_id"]: h for h in hits}
        for it in items:  # tìm bằng chữ: hiển thị nhãn khớp, KHÔNG hiển thị điểm TF-IDF (chỉ để xếp thứ tự)
            h = by.get(it["product_id"], {})
            it["match"], it["match_labels"] = h.get("match", "exact"), h.get("match_labels", [])
            it.pop("score", None)
        if items:
            session["last_results"] = [i["product_id"] for i in items]
        note = " (Dữ liệu cửa hàng chưa có giá nên mình chưa lọc theo giá.)" if re.search(r"dưới|trên|\d+\s*k\b|triệu", text.lower()) else ""
        filters = {k: v for k, v in (("loại", info["labels"].get("kind")), ("màu", info["labels"].get("color")),
                                     ("giới tính", info["labels"].get("gender"))) if v}
        return self._resp("search", "store", describe(info) + note, items=items, filters=filters)

    def _compare(self, text: str, session: dict) -> dict:
        from msa.api.compare import CompareError, compare_products

        ids = resolve_compare_refs(text, session)
        cur = session.get("current_product_id")
        if cur and len(ids) == 1 and cur not in ids and re.search(r"\b(nay|do|vua xem)\b", normalize(text)):
            ids = [cur] + ids
        if len(ids) < 2:
            last = list(session.get("last_results") or [])
            ids = last[:2] if len(last) >= 2 else ids
        if len(ids) < 2:
            return self._resp("compare", "system", "Bạn muốn so sánh những sản phẩm nào ạ? Hãy tìm sản phẩm trước rồi "
                                                   "nói vd 'so sánh cái thứ 1 và thứ 3'.")
        sub = self.catalog[self.catalog.product_id.isin(ids)].copy()
        live = {r[0]: (r[1], r[2]) for r in self.get_con().execute(  # số review đọc SỐNG (catalog là ảnh chụp lúc khởi động)
            f"SELECT product_id, COUNT(*), ROUND(AVG(rating), 2) FROM reviews WHERE is_deleted=0 AND product_id IN "
            f"({','.join('?' * len(ids))}) GROUP BY product_id", ids)}
        sub["n_rev"] = [live.get(i, (0, None))[0] for i in sub.product_id]
        sub["avg_rating"] = [live.get(i, (0, None))[1] for i in sub.product_id]
        sub["rating"] = sub.avg_rating
        sub["rating_count"] = [n if n else None for n in sub.n_rev]
        try:
            table = compare_products(sub, ids)
        except CompareError as e:
            return self._resp("compare", "system", e.message)
        byid = sub.set_index("product_id")
        names = {i: byid.loc[i, "title"] for i in ids}
        lines = []
        for i, pid in enumerate(ids, 1):
            row = byid.loc[pid]
            rv = f"{int(row.n_rev)} review, trung bình {row.avg_rating:.1f}★" if row.n_rev else "chưa có review"
            lines.append(f"{i}. **{names[pid]}** – {rv}")
        hl = [f"- {names[h['product_id']][:40]}: {h['text']}" for h in table["highlights"]
              if h["attribute"] in ("rating", "rating_count")]
        ans = "So sánh theo dữ liệu cửa hàng:\n" + "\n".join(lines) + ("\n" + "\n".join(hl) if hl else "")
        ans += "\n\nBảng thuộc tính bên dưới lấy trực tiếp từ dữ liệu; ô trống ghi “chưa có thông tin”."
        return self._resp("compare", "store", ans, items=self._items([{"product_id": i} for i in ids], with_score=False),
                          table=table)

    def _gemini(self, route: str, text: str) -> dict:
        if self.llm is None or (self.breaker is not None and self.breaker.is_open()):
            return self._resp(route, "system", GEMINI_DOWN)
        out = self.llm.generate(text, system=GEMINI_SYSTEM_PROMPT, temperature=0.3, max_output_tokens=300)
        if out.get("error"):
            if self.breaker is not None:
                self.breaker.record_failure(str(out["error"]))
            return self._resp(route, "system", GEMINI_DOWN, error=str(out["error"])[:200])
        ans = out.get("answer") or ""
        facts = find_store_facts(ans)
        if facts:
            ans = SAFE_REPLACEMENT
        return self._resp(route, "gemini", ans, store_fact_flags=facts, cached=bool(out.get("cached")),
                          llm={"llm": getattr(self.llm, "model", None), "tokens_in": out.get("tokens_in"),
                               "tokens_out": out.get("tokens_out")})

    # ------------------------------------------------------------------ log
    def _log(self, resp: dict, text: str, image: bytes | None, session_id: str, intent: dict | None) -> None:
        if not self.log_path:
            return
        rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "request_id": resp["request_id"],
               "session": hashlib.sha256(session_id.encode()).hexdigest()[:12] if session_id else None,
               "route": resp["route"], "stage": resp.get("stage"), "intent_llm_called": (intent or {}).get("llm_called"),
               "source": resp["source"], "label": resp["label"], "latency_ms": resp.get("latency_ms"),
               "timings": resp.get("timings"), "has_image": image is not None,
               "image_sha": hashlib.sha256(image).hexdigest()[:12] if image else None, "text": text[:200],
               "product_id": resp.get("product_id"), "n_items": len(resp.get("items") or []),
               "n_citations": len(resp.get("citations") or []), "qa_mode": resp.get("qa_mode"),
               "gate": resp.get("gate"), "error": resp.get("error")}
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass


def load_gate(path: str | Path | None = None) -> dict:
    """τ_v + δ của cổng 'ảnh + câu hỏi' (eval/calibrate_visual_gate.py); thiếu file → δ=None (luôn hỏi lại top-3)."""
    from msa.api.searchers import tau_v_from_analysis
    from msa.paths import results_dir

    p = Path(path) if path else results_dir() / "agent" / "visual_gate.json"
    if p.exists():
        d = json.loads(p.read_text(encoding="utf-8"))
        return {"tau_v": d["tau_v"], "delta": d.get("delta"), "source": str(p.name)}
    return {"tau_v": tau_v_from_analysis("dinov2_s"), "delta": None, "source": "tau_v_analysis.json (chưa có δ)"}


def build_agent(review_service: Any, qa: Any, llm: Any = None, breaker: Any = None, visual: Any = None,
                use_llm_router: bool = True, log_path: str | Path | None = None) -> ShopAgent:
    """Ghép Agent từ các thành phần đã nạp (app Streamlit, test, đo latency dùng chung hàm này)."""
    from msa.agent.intent_clf import IntentRouter, LRIntentClassifier
    from msa.api.product_query import PreciseSearcher

    con = review_service.con
    catalog = catalog_frame(con())
    router = IntentRouter(clf=LRIntentClassifier(), llm=llm if use_llm_router else None, breaker=breaker)
    return ShopAgent(router, con, visual=visual, gate=load_gate(), qa=qa, searcher=PreciseSearcher(catalog),
                     catalog=catalog, llm=llm, breaker=breaker, log_path=log_path)
