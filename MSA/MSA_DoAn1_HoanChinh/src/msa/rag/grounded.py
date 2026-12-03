# repo: src/msa/rag/grounded.py
"""Module 2 – Hỏi đáp về 1 SP dựa trên review, có trích dẫn review_id và guard sau sinh (code, không tin LLM).

Luồng `GroundedQA.answer(question, product_id)`:
  0. SP không tồn tại → lỗi; SP không có review → nói rõ + gợi ý thêm review (Module 1), không gọi LLM.
  1. Cache trả lời theo (product_id, câu hỏi chuẩn hoá, cấu hình) – bị xoá khi review của SP đổi.
  2. Retrieve hybrid (BM25 theo SP + Chroma, RRF) top-k=5.
  3. LLM chính (Gemini qua LLMGateway, temperature 0) nếu bộ ngắt mạch đang đóng; lỗi/429 → mở mạch.
     Tuỳ chọn LLM phụ (Ollama) khi Gemini không dùng được.
  4. Guard: tách câu; câu không trích review_id hợp lệ (thuộc các review đã đưa cho LLM = review active của
     đúng SP) bị bỏ; còn 0 câu có trích dẫn → từ chối "Hiện chưa có review nào nói về …".
  5. Không có LLM nào dùng được → chế độ TRÍCH XUẤT: 2–3 câu review liên quan nhất, nguyên văn, kèm nguồn.
Trích dẫn hiển thị: "Tên người review – ID – số sao – trích đoạn".
"""
from __future__ import annotations

import math
import re
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from msa.paths import CHIEN
from msa.rag.pipeline import TOPIC_PATTERNS, load_prompt_blocks
from msa.rag.retriever import tokenize

PROMPT_V2 = CHIEN / "prompts" / "rag_grounded_v2.md"
PROMPT_VERSION = "rag_grounded_v2.0"
NO_INFO_PREFIX = "Hiện chưa có review nào nói về"
NO_INFO_RE = re.compile(r"(hiện\s+)?chưa có (review|đánh giá) nào (nói|đề cập|nhắc)", re.I)
CITE_RE = re.compile(r"\[([^\[\]\n]{1,120})\]")
NO_REVIEW_MSG = ("Sản phẩm này hiện chưa có review nào, nên mình chưa thể trả lời dựa trên đánh giá của khách. "
                 "Bạn có thể thêm review cho sản phẩm ở trang **Chi tiết & review** – trợ lý sẽ dùng ngay review đó.")
EXTRACTIVE_INTRO = "Trợ lý AI tạm thời không khả dụng, nên mình trích nguyên văn các đoạn review liên quan nhất:"
STOP = set("co khong la va thi nay san pham shop cho minh ban nhu the nao vay a ko k duoc rat nhe di cua "  # không có "de": bỏ dấu thì "để" trùng "đế" (đế giày)
           "voi mot nhung cac ma con hay o tai ve len bi roi qua lam".split())


# ------------------------------------------------------------------ bộ ngắt mạch
class CircuitBreaker:
    """Mở mạch sau lỗi LLM: 429 hết quota ngày → 1 giờ; 429 theo phút → retry-after/60 s; lỗi khác → 30 s."""

    def __init__(self, clock: Callable[[], float] = time.time):
        self.clock = clock
        self.open_until = 0.0
        self.last_error: str | None = None
        self.trips = 0

    def is_open(self) -> bool:
        return self.clock() < self.open_until

    def record_failure(self, error: str) -> None:
        e = error or ""
        if "429" in e:
            cool = 3600.0 if "PerDay" in e else 60.0
        else:
            cool = 30.0
        self.open_until = self.clock() + cool
        self.last_error = e[:200]
        self.trips += 1

    def record_success(self) -> None:
        self.open_until = 0.0

    def status(self) -> dict:
        return {"open": self.is_open(), "seconds_left": max(0.0, round(self.open_until - self.clock(), 1)),
                "last_error": self.last_error, "trips": self.trips}


# ------------------------------------------------------------------ tách câu + guard
def split_sentences(text: str) -> list[str]:
    """Tách câu theo . ! ? … và xuống dòng; đoạn chỉ gồm trích dẫn được ghép vào câu trước."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+|\n+", text or "") if p.strip()]
    out: list[str] = []
    for p in parts:
        lead = re.match(r"^(?:\s*\[[^\[\]\n]{1,120}\])+[.,;:]?", p)  # "Vải dày. [r1] Mặc ấm." → [r1] thuộc câu trước
        if out and lead:
            out[-1] = f"{out[-1]} {lead.group(0).strip()}"
            p = p[lead.end():].strip()
        if not p:
            continue
        if out and not CITE_RE.sub("", p).strip(" .,;:-•*"):
            out[-1] = f"{out[-1]} {p}"
        else:
            out.append(p)
    return out


def cited_ids(sentence: str) -> list[str]:
    ids = []
    for grp in CITE_RE.findall(sentence):
        ids += [t.strip() for t in re.split(r"[,;\s]+", grp) if t.strip()]
    return ids


def _drop_invalid_clauses(s: str, valid_ids: set[str]) -> tuple[str, list[str]]:
    """Trong 1 câu có trích dẫn hợp lệ: vế đứng trước một nhóm mã TOÀN mã không hợp lệ bị bỏ cùng nhóm đó.

    "Đế cao su [a], hoặc vải và cao su [x]." (x không hợp lệ) → "Đế cao su [a]." – không để vế không nguồn lọt qua.
    """
    out, removed, pos = [], [], 0
    for m in CITE_RE.finditer(s):
        seg = s[pos:m.start()]
        ok = any(t.strip() in valid_ids for t in re.split(r"[,;\s]+", m.group(1)))
        if ok:
            out.append(seg + m.group(0))
        elif seg.strip(" ,;:.-"):
            removed.append(seg.strip(" ,;:"))
        pos = m.end()
    tail = s[pos:]
    text = "".join(out).rstrip(" ,;:") + (tail if not tail.strip(" .!?…") else (" " + tail.strip()))
    text = re.sub(r"\s+([.,;:!?])", r"\1", text).strip()
    if text and text[-1] not in ".!?…":
        text += "."
    return text, removed


def guard(answer: str, valid_ids: set[str]) -> dict:
    """Giữ câu có ≥ 1 review_id hợp lệ (bỏ mã không hợp lệ trong câu đó); giữ câu "chưa có review nào nói về …".

    Trả {sentences: [(text, [ids])], dropped: [text], no_info: [text], n_cited}.
    """
    kept, dropped, no_info = [], [], []
    for s in split_sentences(answer):
        ids = cited_ids(s)
        good = [i for i in dict.fromkeys(ids) if i in valid_ids]
        if good:
            clean, removed = _drop_invalid_clauses(s, valid_ids)
            kept.append((clean, good))
            dropped.extend(removed)
        elif NO_INFO_RE.search(s) and not ids:
            no_info.append(s)
        else:
            dropped.append(s)
    return {"sentences": kept, "dropped": dropped, "no_info": no_info, "n_cited": len(kept)}


def render(kept: list[tuple[str, list[str]]], no_info: list[str], order: list[str]) -> str:
    """Thay nhóm [review_id] bằng số thứ tự trích dẫn [1][2] theo `order`."""
    num = {rid: i + 1 for i, rid in enumerate(order)}

    def repl(m: re.Match) -> str:
        ids = [t.strip() for t in re.split(r"[,;\s]+", m.group(1)) if t.strip() in num]
        return "".join(f"[{num[i]}]" for i in dict.fromkeys(ids))

    lines = [re.sub(r"\s+([.,;:!?])", r"\1", CITE_RE.sub(repl, s)) for s, _ in kept] + no_info
    return " ".join(lines).strip()


def topic_of(question: str) -> str:
    q = question.lower()
    for pat, topic in TOPIC_PATTERNS:
        if re.search(pat, q):
            return topic
    return "nội dung bạn hỏi"


def no_info_message(question: str) -> str:
    return f"{NO_INFO_PREFIX} {topic_of(question)} của sản phẩm này."


# ------------------------------------------------------------------ trích đoạn
def _review_sentences(text: str) -> list[str]:
    parts = [p.strip(" -•*") for p in re.split(r"(?<=[.!?…])\s+|\n+", text or "") if len(p.strip()) > 3]
    return parts or [text]


def _idf(docs: list[list[str]]) -> dict[str, float]:
    df = Counter(t for d in docs for t in set(d))
    n = len(docs)
    return {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}


def best_snippet(text: str, query: str, max_chars: int = 220) -> tuple[str, float]:
    """Câu trong review khớp `query` nhiều nhất (theo âm tiết bỏ dấu, bỏ hư từ), cắt ≤ max_chars."""
    qt = [t for t in tokenize(query) if t not in STOP]
    sents = _review_sentences(text)
    toks = [tokenize(s) for s in sents]
    idf = _idf(toks)
    scores = [sum(idf.get(t, 0) for t in set(qt) & set(tk)) for tk in toks]
    j = max(range(len(sents)), key=lambda i: scores[i])
    return window(sents[j], set(qt), max_chars), scores[j]


def window(s: str, qt: set[str], max_chars: int = 220) -> str:
    """Cắt câu dài thành cửa sổ từ chứa nhiều từ khoá nhất (review Shopee hay không có dấu câu)."""
    if len(s) <= max_chars:
        return s
    words = s.split()
    hit = [bool(set(tokenize(w)) & qt) for w in words]
    best, best_i, i, j, cnt, length = -1, 0, 0, 0, 0, 0
    while j < len(words):  # cửa sổ trượt theo số ký tự
        length += len(words[j]) + 1
        cnt += hit[j]
        while length > max_chars and i <= j:
            length -= len(words[i]) + 1
            cnt -= hit[i]
            i += 1
        if cnt > best:
            best, best_i = cnt, i
        j += 1
    out, n = [], 0
    for w in words[best_i:]:
        if n + len(w) + 1 > max_chars - 2:
            break
        out.append(w)
        n += len(w) + 1
    return ("…" if best_i > 0 else "") + " ".join(out) + ("…" if best_i + len(out) < len(words) else "")


def extractive_answer(question: str, chunks: list[dict], n: int = 3) -> tuple[list[dict], bool]:
    """Chọn 2–3 câu review liên quan nhất (mỗi review tối đa 1 câu). Trả (citations, có_khớp_từ_khoá)."""
    qt = set(t for t in tokenize(question) if t not in STOP)
    idf = _idf([tokenize(c["text"]) for c in chunks])
    scored = []
    for rank, c in enumerate(chunks):
        best, best_sc = None, -1.0
        for s in _review_sentences(c["text"]):
            sc = sum(idf.get(t, 0) for t in qt & set(tokenize(s)))
            if sc > best_sc:
                best, best_sc = s, sc
        scored.append((best_sc, -rank, c, best))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    picked = [x for x in scored if x[0] > 0][:n]
    matched = bool(picked)
    if len(picked) < 2:  # vẫn đưa tối thiểu 2 đoạn đứng đầu retrieval (đánh dấu khớp yếu)
        picked = (picked + [x for x in sorted(scored, key=lambda x: x[1], reverse=True) if x not in picked])[:2]
    return [{"chunk": c, "excerpt": window(s, qt), "score": sc} for sc, _, c, s in picked], matched


# ------------------------------------------------------------------ pipeline
class GroundedQA:
    def __init__(self, get_con: Callable[[], Any], retriever: Any, llm: Any = None, answer_cache: Any = None,
                 breaker: CircuitBreaker | None = None, local_llm: Any = None, k: int = 5,
                 prompt_path: Path = PROMPT_V2, temperature: float = 0.0, max_output_tokens: int = 400):
        self.get_con, self.retriever, self.llm, self.local_llm = get_con, retriever, llm, local_llm
        self.answer_cache, self.k = answer_cache, k
        self.breaker = breaker or CircuitBreaker()
        self.blocks = load_prompt_blocks(prompt_path)
        self.gen_kw = {"temperature": temperature, "max_output_tokens": max_output_tokens}

    # ---- tiện ích
    def _llm_name(self, llm: Any) -> str:
        return getattr(llm, "model", None) or getattr(llm, "name", None) or type(llm).__name__

    def variant(self) -> str:
        return f"{self._llm_name(self.llm) if self.llm else 'none'}|{PROMPT_VERSION}|k{self.k}|{self.retriever.name}"

    def build_prompt(self, question: str, product: dict, chunks: list[dict], n_reviews: int) -> str:
        ctx = "\n".join(f"[{c['review_id']}] ({c.get('rating')}★) {c['text'][:450]}" for c in chunks)
        return self.blocks["user"].format(title=product["title"], n_reviews=n_reviews, k=len(chunks), contexts=ctx,
                                          question=question)

    def _citations(self, order: list[str], by_id: dict[str, dict], focus: dict[str, str]) -> list[dict]:
        out = []
        for i, rid in enumerate(order, 1):
            c = by_id[rid]
            ex, _ = best_snippet(c["text"], focus.get(rid, ""))
            out.append({"n": i, "review_id": rid, "product_id": c["product_id"], "field": "review",
                        "chunk_id": c.get("chunk_id") or f"{c['product_id']}::review::{rid}",
                        "author_name": c.get("author_name") or "?", "rating": c.get("rating"), "excerpt": ex})
        return out

    def _resp(self, t0: float, **kw: Any) -> dict:
        base = {"route": "qa", "confidence": 0.0, "source": "internal", "label": "store", "answer": "", "items": [],
                "citations": [], "refused": False, "mode": None, "request_id": uuid.uuid4().hex,
                "llm": None, "guard": None, "contexts": []}
        base.update(kw)
        base["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return base

    # ---- chính
    def answer(self, question: str, product_id: str, use_cache: bool = True, force_mode: str | None = None) -> dict:
        """force_mode: None (tự động) | 'extractive' (bỏ qua LLM) – dùng cho test/đánh giá."""
        t0 = time.perf_counter()
        con = self.get_con()
        row = con.execute("SELECT * FROM products WHERE product_id = ?", (product_id,)).fetchone()
        if row is None:
            return self._resp(t0, answer=f"Không tìm thấy sản phẩm {product_id}.", label="system", refused=True,
                              mode="error")
        product = dict(row)
        n_reviews = con.execute("SELECT COUNT(*) FROM reviews WHERE product_id=? AND is_deleted=0",
                                (product_id,)).fetchone()[0]
        items = [{"product_id": product_id, "title": product["title"]}]
        if n_reviews == 0:
            return self._resp(t0, answer=NO_REVIEW_MSG, label="system", refused=True, mode="no_reviews", items=items)
        variant = self.variant()
        if use_cache and self.answer_cache and force_mode is None:
            hit = self.answer_cache.get(product_id, question, variant)
            if hit:
                return self._resp(t0, **{**hit, "cached": True, "request_id": uuid.uuid4().hex})
        chunks = self.retriever.search(question, product_id, k=self.k)
        by_id = {c["review_id"]: c for c in chunks}
        common = {"items": items, "contexts": [c["review_id"] for c in chunks],
                  "confidence": round(float(chunks[0].get("rrf", 0.0)), 4) if chunks else 0.0}

        attempts = []
        if force_mode != "extractive":
            for llm, is_primary in ((self.llm, True), (self.local_llm, False)):
                if llm is None or (is_primary and self.breaker.is_open()):
                    if llm is not None:
                        attempts.append({"llm": self._llm_name(llm), "skipped": "circuit_open"})
                    continue
                prompt = self.build_prompt(question, product, chunks, n_reviews)
                res = llm.generate(prompt, system=self.blocks["system"], **self.gen_kw)
                meta = {k: res.get(k) for k in ("cached", "tokens_in", "tokens_out", "tokens_thinking", "latency_ms",
                                                "error", "source")}
                meta["llm"] = self._llm_name(llm)
                attempts.append(meta)
                if res.get("error") or res.get("source") == "fallback":
                    if is_primary:
                        self.breaker.record_failure(str(res.get("error")))
                    continue
                if is_primary:
                    self.breaker.record_success()
                g = guard(res["answer"], set(by_id))
                order = list(dict.fromkeys(i for _, ids in g["sentences"] for i in ids))
                focus = {}
                for s, ids in g["sentences"]:
                    for i in ids:
                        focus[i] = focus.get(i, "") + " " + s + " " + question
                gmeta = {"kept": g["n_cited"], "dropped": len(g["dropped"]), "dropped_text": g["dropped"],
                         "no_info": len(g["no_info"]), "raw_answer": res["answer"]}
                if g["n_cited"] == 0:
                    ans = g["no_info"][0] if g["no_info"] else no_info_message(question)
                    out = self._resp(t0, **common, answer=ans, refused=True, mode="llm", llm=meta, guard=gmeta,
                                     llm_attempts=attempts)
                else:
                    out = self._resp(t0, **common, answer=render(g["sentences"], g["no_info"], order),
                                     citations=self._citations(order, by_id, focus), mode="llm", llm=meta,
                                     guard=gmeta, llm_attempts=attempts)
                if self.answer_cache and is_primary:
                    key = llm.cache_key(prompt, self.blocks["system"], dict(self.gen_kw)) if hasattr(llm, "cache_key") else None
                    self.answer_cache.put(product_id, question, {k: v for k, v in out.items()
                                                                if k not in ("latency_ms", "request_id")},
                                          variant=variant, llm_key=key)
                return out

        # ---- chế độ trích xuất (không LLM)
        picked, matched = extractive_answer(question, chunks)
        if not matched:
            return self._resp(t0, **common, answer=no_info_message(question), refused=True, mode="extractive",
                              llm_attempts=attempts)
        order = [p["chunk"]["review_id"] for p in picked]
        cites = self._citations(order, by_id, {})
        for c, p in zip(cites, picked):
            c["excerpt"] = p["excerpt"]
        lines = [EXTRACTIVE_INTRO] + [f"- “{c['excerpt']}” [{c['n']}]" for c in cites]
        return self._resp(t0, **common, answer="\n".join(lines), citations=cites, mode="extractive",
                          llm_attempts=attempts)


SUMMARY_VERSION = "rag_summary_v2.1"
SUMMARY_KEY = "__tom_tat_khach_quan__"   # khoá cache trả lời (xoá cùng cache của SP khi review đổi)
SUMMARY_GROUPS = [("uu_diem", "Ưu điểm"), ("nhuoc_diem", "Nhược điểm"), ("trai_chieu", "Ý kiến trái chiều")]


def review_stats(con: Any, product_id: str) -> dict:
    """Thống kê review bằng CODE (không LLM): số review, điểm TB, phân bố sao, tỉ lệ ≥ 4★ / ≤ 2★."""
    rows = con.execute("SELECT rating, COUNT(*) FROM reviews WHERE product_id=? AND is_deleted=0 GROUP BY rating",
                       (product_id,)).fetchall()
    dist = {s: 0 for s in range(1, 6)}
    for r, n in rows:
        dist[int(r)] = int(n)
    n = sum(dist.values())
    avg = round(sum(s * c for s, c in dist.items()) / n, 2) if n else None
    return {"n": n, "avg": avg, "dist": dist, "pos_share": round((dist[4] + dist[5]) / n, 3) if n else None,
            "neg_share": round((dist[1] + dist[2]) / n, 3) if n else None}


def balanced_reviews(con: Any, product_id: str, limit: int = 24) -> list[dict]:
    """Chọn ≤ limit review CÂN BẰNG theo số sao (mỗi mức sao lấy theo tỉ lệ, tối thiểu 2 nếu có), ưu tiên review dài
    (nhiều thông tin) rồi mới nhất – để bản tóm tắt nghe đủ hai phía chứ không chỉ phía đông hơn."""
    rows = [dict(r) for r in con.execute(
        "SELECT review_id, product_id, author_name, rating, text, created_at FROM reviews "
        "WHERE product_id=? AND is_deleted=0 ORDER BY length(text) DESC, created_at DESC", (product_id,))]
    if len(rows) <= limit:
        return rows
    by = {s: [r for r in rows if r["rating"] == s] for s in range(1, 6)}
    quota = {s: min(len(v), max(2, round(limit * len(v) / len(rows)))) for s, v in by.items()}
    while sum(quota.values()) > limit:  # bớt ở mức sao đông nhất
        s = max(quota, key=lambda x: (quota[x], x))
        quota[s] -= 1
    picked = [r for s in range(1, 6) for r in by[s][: quota[s]]]
    return sorted(picked, key=lambda r: r["created_at"] or "", reverse=True)


def _parse_json(text: str) -> dict | None:
    import json

    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def guard_summary(obj: dict, valid_ids: set[str]) -> tuple[dict, dict]:
    """Giữ ý có ≥ 1 review_id hợp lệ (bỏ mã sai); bỏ con số do LLM tự đưa (thống kê là việc của code)."""
    out, dropped = {}, []
    for key, _ in SUMMARY_GROUPS:
        kept = []
        for it in (obj.get(key) or [])[:5]:
            if not isinstance(it, dict):
                continue
            ids = [str(i).strip(" []") for i in (it.get("ids") or [])]
            good = list(dict.fromkeys(i for i in ids if i in valid_ids))
            text = re.sub(r"\s*\[[^\]]*\]", "", str(it.get("y") or "")).strip()
            if good and text:
                kept.append({"y": text, "ids": good})
            else:
                dropped.append(text or str(it)[:80])
        out[key] = kept
    tt = str(obj.get("tom_tat") or "").strip()
    out["tom_tat"] = "" if re.search(r"\d", tt) else re.sub(r"\s*\[[^\]]*\]", "", tt)
    return out, {"dropped": dropped, "n_kept": sum(len(out[k]) for k, _ in SUMMARY_GROUPS)}


def extractive_summary(reviews: list[dict], n: int = 2) -> dict:
    """Không có LLM: trích nguyên văn review khen (≥ 4★) và chê (≤ 2★) dài nhất – không diễn giải."""
    pos = [r for r in reviews if r["rating"] >= 4][:n]
    neg = [r for r in reviews if r["rating"] <= 2][:n]
    cut = lambda t: (t[:180] + "…") if len(t) > 180 else t  # noqa: E731
    return {"uu_diem": [{"y": f"“{cut(r['text'])}”", "ids": [r["review_id"]]} for r in pos],
            "nhuoc_diem": [{"y": f"“{cut(r['text'])}”", "ids": [r["review_id"]]} for r in neg],
            "trai_chieu": [], "tom_tat": ""}


def _summary_answer(s: dict, stats: dict, order: list[str], mode: str) -> str:
    num = {rid: i + 1 for i, rid in enumerate(order)}
    lines = []
    if mode == "extractive":
        lines.append(EXTRACTIVE_INTRO.replace("liên quan nhất", "khen và chê tiêu biểu"))
    elif s.get("tom_tat"):
        lines.append(s["tom_tat"])
    for key, lab in SUMMARY_GROUPS:
        if s.get(key):
            lines.append(f"\n**{lab}**")
            for it in s[key]:
                k = len(it["ids"])
                lines.append(f"- {it['y']} ({k} review) " + "".join(f"[{num[i]}]" for i in it["ids"]))
    if not any(s.get(k) for k, _ in SUMMARY_GROUPS):
        lines.append("Các review hiện có chưa đủ nội dung để tóm tắt ưu / nhược điểm.")
    return "\n".join(lines).strip()


def _summarize(self: "GroundedQA", product_id: str, use_cache: bool = True, force_mode: str | None = None,
               limit: int = 24) -> dict:
    """Tóm tắt KHÁCH QUAN về SP từ review: thống kê bằng code + ưu / nhược / trái chiều có trích review_id.

    1 lời gọi LLM (JSON), cache theo SP (tự xoá khi review đổi); hết quota / lỗi → trích xuất nguyên văn khen & chê.
    """
    t0 = time.perf_counter()
    con = self.get_con()
    row = con.execute("SELECT * FROM products WHERE product_id = ?", (product_id,)).fetchone()
    if row is None:
        return self._resp(t0, route="summary", answer=f"Không tìm thấy sản phẩm {product_id}.", label="system",
                          refused=True, mode="error")
    product = dict(row)
    stats = review_stats(con, product_id)
    items = [{"product_id": product_id, "title": product["title"]}]
    if stats["n"] == 0:
        return self._resp(t0, route="summary", answer=NO_REVIEW_MSG, label="system", refused=True, mode="no_reviews",
                          items=items, stats=stats)
    variant = f"{self._llm_name(self.llm) if self.llm else 'none'}|{SUMMARY_VERSION}|n{limit}"
    if use_cache and self.answer_cache and force_mode is None:
        hit = self.answer_cache.get(product_id, SUMMARY_KEY, variant)
        if hit:
            return self._resp(t0, **{**hit, "cached": True, "request_id": uuid.uuid4().hex, "stats": stats})
    revs = balanced_reviews(con, product_id, limit)
    by_id = {r["review_id"]: r for r in revs}
    common = {"route": "summary", "items": items, "contexts": list(by_id), "stats": stats, "n_used": len(revs)}
    attempts, summary, mode, gmeta, meta, key = [], None, "extractive", None, None, None
    llm = self.llm
    if force_mode != "extractive" and llm is not None and not self.breaker.is_open():
        ctx = "\n".join(f"[{r['review_id']}] ({r['rating']}★) {r['text'][:400]}" for r in revs)
        prompt = self.blocks["summary_user"].format(title=product["title"], k=len(revs), n_reviews=stats["n"],
                                                    contexts=ctx)
        kw = {**self.gen_kw, "max_output_tokens": 900, "json_mode": True}
        res = llm.generate(prompt, system=self.blocks["summary_system"], **kw)
        meta = {k: res.get(k) for k in ("cached", "tokens_in", "tokens_out", "latency_ms", "error", "source")}
        meta["llm"] = self._llm_name(llm)
        attempts.append(meta)
        obj = None if (res.get("error") or res.get("source") == "fallback") else _parse_json(res.get("answer", ""))
        if obj is None:
            if res.get("error") or res.get("source") == "fallback":
                self.breaker.record_failure(str(res.get("error")))
        else:
            self.breaker.record_success()
            summary, gmeta = guard_summary(obj, set(by_id))
            gmeta["raw_answer"] = res.get("answer")
            mode = "llm"
            key = llm.cache_key(prompt, self.blocks["summary_system"], kw) if hasattr(llm, "cache_key") else None
    elif llm is not None and force_mode != "extractive":
        attempts.append({"llm": self._llm_name(llm), "skipped": "circuit_open"})
    if summary is None:
        summary = extractive_summary(revs)
    order = list(dict.fromkeys(i for k, _ in SUMMARY_GROUPS for it in summary[k] for i in it["ids"]))
    cites = self._citations(order, by_id, {})
    if mode == "extractive":
        for c in cites:
            c["excerpt"] = by_id[c["review_id"]]["text"][:220]
    out = self._resp(t0, **common, answer=_summary_answer(summary, stats, order, mode), citations=cites, mode=mode,
                     summary=summary, llm=meta, guard=gmeta, llm_attempts=attempts)
    if self.answer_cache and mode == "llm":
        self.answer_cache.put(product_id, SUMMARY_KEY, {k: v for k, v in out.items() if k not in ("latency_ms", "request_id")},
                              variant=variant, llm_key=key)
    return out


GroundedQA.summarize = _summarize


def format_citation(c: dict) -> str:
    """Dạng hiển thị: Tên người review – ID – số sao – trích đoạn."""
    stars = "★" * int(c.get("rating") or 0)
    return f"{c['author_name']} – {c['review_id']} – {stars} ({c.get('rating')}/5) – “{c['excerpt']}”"
