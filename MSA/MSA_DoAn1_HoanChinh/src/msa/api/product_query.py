# repo: src/msa/api/product_query.py
"""Tìm sản phẩm CHÍNH XÁC theo loại cụ thể + màu + giới tính (bổ sung cho TextSearcher của Hoàng).

Vấn đề của bản cũ: `parse_filters_vi` chỉ lọc theo nhóm lớn (quần áo / giày dép…) nên "áo khoác xanh lá" chỉ có 3 SP khớp
mà vẫn lấp đủ 10 bằng áo thun, kurta; "quần jean nam" ra quần short trước quần jean; "giày" ra toàn dép.
Cách làm ở đây:
1. Mỗi SP được gán **loại cụ thể** (`kind`, ~28 loại: áo khoác, áo thun, sơ mi, quần jean, giày cao gót, dép tông…):
   theo `articleType` của FPI nếu có; không thì theo danh từ trong tiêu đề (EN: danh từ CUỐI tiêu đề FPI;
   VI: danh từ ĐẦU tiêu đề Shopee); không thì suy từ sub_category (tập loại có thể).
2. Câu hỏi được phân tích thành loại cụ thể (hoặc nhóm: "áo", "quần", "giày", "dép"…), họ màu, giới tính.
3. **Lọc cứng** loại + màu + giới tính; xếp hạng trong nhóm khớp bằng TF-IDF (TextSearcher) + đa dạng hoá.
   Thiếu SP khớp đủ → chỉ bổ sung SP CÙNG LOẠI khác màu (gắn `match="related"`, nói rõ trong câu trả lời) –
   không bao giờ lấp bằng loại khác.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .text_search import COLOR_FAMILY, TextSearcher

# kind → (product_type, nhóm, articleType FPI, regex tiêu đề EN, regex VI (câu hỏi + tiêu đề Shopee), tên VI)
KINDS: dict[str, tuple] = {
    "jacket": ("clothing", "ao", ["Jackets", "Rain Jacket"], r"jackets?|windcheaters?|parkas?|anoraks?|rain ?coats?",
               r"áo khoác|áo gió|áo phao|áo bomber|áo jacket|áo dù|áo chống nắng|áo măng tô|áo choàng|jacket", "áo khoác"),
    "blazer": ("clothing", "ao", ["Blazers"], r"blazers?|waistcoats?",
               r"áo vest|áo blazer|áo gile|áo gilê|blazer|vest", "áo vest / blazer"),
    "sweater": ("clothing", "ao", ["Sweaters", "Sweatshirts"], r"sweaters?|sweatshirts?|hoodies?|cardigans?|pullovers?",
                r"áo len|áo nỉ|áo hoodie|áo sweater|áo cardigan|hoodie|sweater|cardigan", "áo len / nỉ"),
    "tshirt": ("clothing", "ao", ["Tshirts"], r"t-?shirts?|tees?|polos?|jerseys?",
               r"áo thun|áo phông|áo polo|áo t-?shirt|áo cộc tay|áo tee|áo bóng đá|áo đấu|áo thể thao|t-?shirt|polo",
               "áo thun"),
    "shirt": ("clothing", "ao", ["Shirts"], r"shirts?",
              r"áo sơ ?mi|sơ ?mi|áo somi|somi", "áo sơ mi"),
    "kurta": ("clothing", "ao", ["Kurtas"], r"kurtas?|kurtis?", r"kurta|kurti", "áo kurta"),
    "top": ("clothing", "ao", ["Tops"], r"tops?|tank|camisoles?|tunics?",
            r"áo kiểu|áo croptop|áo crop top|croptop|áo hai dây|áo 2 dây|áo ba lỗ|áo ống|áo yếm|áo body|tank top",
            "áo kiểu nữ"),
    "jeans": ("clothing", "quan", ["Jeans"], r"jeans|jeggings?|denims?",
              r"quần jeans?|quần bò|quần denim|jeans?", "quần jean"),
    "shorts": ("clothing", "quan", ["Shorts"], r"shorts?|bermudas?",
               r"quần short|quần shorts|quần sooc|quần soóc|quần sọt|quần đùi|quần ngắn|short", "quần short"),
    "track_pants": ("clothing", "quan", ["Track Pants"], r"track ?pants?|joggers?|lounge ?pants?|track ?suits?",
                    r"quần jogger|quần thể thao|quần nỉ|quần track|jogger", "quần thể thao / jogger"),
    "leggings": ("clothing", "quan", ["Leggings", "Capris"], r"leggings?|capris?|tights",
                 r"quần legging|legging|quần lửng|quần capri|quần tất", "quần legging / lửng"),
    "trousers": ("clothing", "quan", ["Trousers"], r"trousers?|chinos?|pants|slacks",
                 r"quần tây|quần âu|quần kaki|quần khaki|quần vải|quần dài|quần ống rộng|quần ống suông|quần baggy|"
                 r"quần culottes|quần công sở", "quần tây / kaki"),
    "skirt": ("clothing", "vay", ["Skirts"], r"skirts?", r"chân váy|váy chữ a|skirt", "chân váy"),
    "dress": ("clothing", "vay", ["Dresses", "Jumpsuit"], r"dress(?:es)?|gowns?|jumpsuits?|frocks?|playsuits?|dungarees?",
              r"váy|đầm|jumpsuit|áo dài|yếm", "váy / đầm"),
    "heels": ("footwear", "giay", ["Heels"], r"heels?|pumps?|wedges?|stilettos?",
              r"giày cao gót|cao gót|giày đế xuồng|đế xuồng|guốc|giày gót", "giày cao gót"),
    "flats": ("footwear", "giay", ["Flats"], r"flats?|ballerinas?|bellies|belly",
              r"giày búp bê|búp bê|giày bệt|giày đế bệt|đế bệt|giày lười nữ", "giày búp bê / bệt"),
    "formal_shoe": ("footwear", "giay", ["Formal Shoes"], r"formal|loafers?|derby|oxfords?|brogues?|moccasins?",
                    r"giày tây|giày da|giày lười|giày công sở|giày mọi|loafer|giày oxford", "giày tây / da"),
    "sneaker": ("footwear", "giay", ["Sports Shoes", "Casual Shoes"],
                r"sports? shoes?|sneakers?|running|trainers?|casual shoes?|shoes?",
                r"giày thể thao|sneaker|giày chạy bộ|giày chạy|giày tập|giày sneaker|giày vải|giày thường", "giày thể thao"),
    "boot": ("footwear", "giay", [], r"boots?", r"giày boot|bốt|boot|giày cổ cao", "giày boot"),
    "sandal": ("footwear", "dep", ["Sandals", "Sports Sandals"], r"sandals?|floaters?",
               r"sandal|xăng đan|dép quai hậu|dép sandal", "sandal"),
    "flipflop": ("footwear", "dep", ["Flip Flops"], r"flip ?flops?|slippers?|slides?|chappals?",
                 r"dép tông|dép lê|dép lào|dép xỏ ngón|dép kẹp|dép đi trong nhà|dép bánh mì|dép quai ngang|dép bông|dép",
                 "dép lê / tông"),
    "beanie": ("headwear", "mu", [], r"beanies?|skull ?caps?", r"mũ len|nón len|beanie", "mũ len"),
    "hat": ("headwear", "mu", ["Hat"], r"hats?|fedoras?|buckets?|panamas?",
            r"mũ bucket|nón bucket|mũ rộng vành|nón rộng vành|mũ cói|nón cói|nón tai bèo|mũ tai bèo|mũ phớt|bucket",
            "mũ rộng vành / bucket"),
    "cap": ("headwear", "mu", ["Caps"], r"caps?",
            r"mũ lưỡi trai|nón lưỡi trai|lưỡi trai|nón kết|mũ kết|snapback|mũ cap", "mũ lưỡi trai"),
    "backpack": ("accessory", "tui", ["Backpacks"], r"backpacks?|rucksacks?", r"balo|ba lô|backpack", "balo"),
    "other_bag": ("accessory", "tui", ["Laptop Bag", "Messenger Bag", "Duffel Bag"],
                  r"laptop|messenger|duffel|duffle|travel bag|gym bag|sleeve",
                  r"túi laptop|túi du lịch|túi đeo chéo|túi trống|túi máy tính", "túi laptop / du lịch / đeo chéo"),
    "handbag": ("accessory", "tui", ["Handbags", "Clutches"], r"handbags?|clutch(?:es)?|totes?|purses?|bags?",
                r"túi xách|túi tote|ví cầm tay|clutch|túi", "túi xách"),
    # trang sức / phụ kiện tóc / tất / khẩu trang: thuộc phạm vi từ 01/12/2026 (msa.store.scope)
    "earrings": ("accessory", "trangsuc", [], r"earrings?|studs?", r"bông tai|khuyên tai|hoa tai|khuyên tròn|khuyên (nam|nữ|bạc|đá|titan)",
                 "bông tai"),
    "ring": ("accessory", "trangsuc", [], r"rings?", r"nhẫn", "nhẫn"),
    "necklace": ("accessory", "trangsuc", [], r"necklaces?|pendants?|chains?", r"dây chuyền|vòng cổ|mặt dây", "dây chuyền"),
    "bracelet": ("accessory", "trangsuc", [], r"bracelets?|bangles?", r"vòng tay|lắc tay", "vòng tay"),
    "hair_acc": ("accessory", "khac", [], r"hair ?(clips?|bands?|ties?)|scrunchies?|headbands?",
                 r"kẹp tóc|dây buộc tóc|buộc tóc|cột tóc|dây cột tóc|băng đô|scrunchies?|dán tóc|cố định tóc|phụ kiện tóc|bờm",
                 "phụ kiện tóc"),
    "socks": ("accessory", "khac", [], r"socks?", r"tất(?! cả)|vớ", "tất / vớ"),
    "mask": ("accessory", "khac", [], r"face ?masks?", r"khẩu trang", "khẩu trang"),
    "belt": ("accessory", "khac", ["Belts"], r"belts?", r"thắt lưng|dây nịt|dây lưng|belt", "thắt lưng"),
    "sunglasses": ("accessory", "khac", ["Sunglasses"], r"sunglass(?:es)?|aviators?|wayfarers?|glasses|eyewear",
                   r"kính râm|kính mát|kính", "kính"),
}
ART2KIND = {a: k for k, v in KINDS.items() for a in v[2]}
# nhóm (từ chung chung trong câu hỏi) → các loại thuộc nhóm
GROUP_WORDS = [(r"áo", "ao", "áo"), (r"quần", "quan", "quần"), (r"giày|giầy", "giay", "giày"), (r"dép", "dep", "dép"),
               (r"mũ|nón", "mu", "mũ / nón"), (r"túi|giỏ xách", "tui", "túi"), (r"trang sức", "trangsuc", "trang sức"), (r"phụ kiện", "phukien", "phụ kiện")]
GROUP_KINDS = {g: {k for k, v in KINDS.items() if v[1] == g} for g in {v[1] for v in KINDS.values()}}
GROUP_KINDS["phukien"] = GROUP_KINDS["tui"] | GROUP_KINDS["khac"] | GROUP_KINDS["trangsuc"]  # mọi loại phụ kiện
# sub_category (taxonomy chung) → loại có thể có khi tiêu đề không nói rõ
SUB2KINDS = {"sneaker": {"sneaker"}, "leather_shoe": {"formal_shoe"}, "heel_flat": {"heels", "flats"},
             "heel_flat*": {"heels", "flats"}, "sandal": {"sandal", "flipflop"}, "boot": {"boot"},
             "top": {"tshirt", "shirt", "top", "kurta", "sweater"}, "outerwear": {"jacket", "blazer"},
             "bottom": GROUP_KINDS["quan"] | {"skirt"}, "dress": {"dress"}, "cap": {"cap"}, "beanie": {"beanie"},
             "bucket": {"hat"}, "wide_brim": {"hat"}, "wide_brim*": {"hat"}, "bag": GROUP_KINDS["tui"],
             "belt": {"belt"}, "eyewear": {"sunglasses"},
             "jewelry": GROUP_KINDS["trangsuc"], "hair_accessory": {"hair_acc"}, "socks": {"socks"}, "mask": {"mask"}}

VI_COLORS = [  # cụm dài trước; "xanh" đứng riêng xử lý sau
    (r"xanh lá cây|xanh lá|xanh lục|xanh rêu|xanh olive|xanh bộ đội|xanh quân đội|xanh bơ|xanh mint|xanh ngọc lá", "green"),
    (r"xanh dương|xanh navy|xanh lam|xanh da trời|xanh biển|xanh nước biển|xanh tím than|xanh than|xanh đen|xanh coban|"
     r"xanh jeans?|xanh bò|navy", "blue"),
    (r"đen", "black"), (r"trắng", "white"), (r"xám|ghi|tro", "grey"), (r"bạc", "silver"), (r"đỏ|đô|mận", "red"),
    (r"hồng", "pink"), (r"tím", "purple"), (r"vàng gold|nhũ vàng", "gold"), (r"vàng", "yellow"), (r"cam", "orange"),
    (r"nâu|bò sữa|cà phê|da bò", "brown"), (r"be|kem|nude", "beige"), (r"nhiều màu|sặc sỡ|họa tiết", "multi"),
]
# màu SP trong SQLite đi theo COLOR_MAP của 03_clean (cream→white, gold→yellow) còn API theo COLOR_FAMILY (cream→beige):
# chấp nhận cả hai họ để không loại nhầm.
COLOR_ALIASES = {"beige": {"beige", "white"}, "gold": {"gold", "yellow"}, "silver": {"silver", "grey"}}
GENDER_WORDS = [(r"bé trai|con trai|trẻ em trai|cậu bé|boys?", {"Boys"}),
                (r"bé gái|trẻ em gái|cô bé|girls?", {"Girls"}),
                (r"trẻ em|trẻ con|em bé|cho bé|của bé|kids?", {"Boys", "Girls"}),
                (r"nam nữ|unisex|cả nam và nữ|đôi|cặp", {"Unisex"})]


def _n(s: str | None) -> str:
    return unicodedata.normalize("NFC", s or "").lower().strip()


def _find(pattern: str, text: str) -> list[re.Match]:
    return list(re.finditer(rf"(?<!\w)(?:{pattern})(?!\w)", text))


_HAS_VI = re.compile(r"[ăâđêôơưạảãáàặẳẵắằậẩẫấầẹẻẽéèệểễếềịỉĩíìọỏõóòộổỗốồợởỡớờụủũúùựửữứừỵỷỹýỳ]")


def product_kinds(title: str | None, article_type: str | None = None, sub_category: str | None = None) -> frozenset:
    """Loại cụ thể của 1 SP (tập 1 phần tử nếu chắc chắn; nhiều phần tử nếu chỉ biết nhóm; rỗng nếu không biết).

    Thứ tự: danh từ loại CỤ THỂ trong tiêu đề (khách đọc tiêu đề; nhãn articleType FPI có chỗ mâu thuẫn tiêu đề,
    vd "Rocia Women Black Flats" gắn Heels) → articleType → danh từ chung chung trong tiêu đề ("Black Shoes",
    "Blue Bag") kết hợp sub_category → sub_category.
    """
    t = _n(title)
    k, generic = title_kind(t)
    if k and not generic:
        return frozenset({k})
    if article_type in ART2KIND:
        return frozenset({ART2KIND[article_type]})
    if k:
        if k == "sneaker" and sub_category in ("leather_shoe", "heel_flat", "heel_flat*", "boot"):
            return frozenset(SUB2KINDS[sub_category])
        return frozenset({k})
    return frozenset(SUB2KINDS.get(sub_category or "", set()))


def title_kind(t: str) -> tuple[str | None, bool]:
    """(loại theo tiêu đề, có phải danh từ chung chung không). EN: danh từ CUỐI; VI: danh từ ĐẦU tiêu đề."""
    t = _n(t)
    vi = bool(_HAS_VI.search(t))
    best = None  # (khoá xếp, kind, match)
    for k, v in KINDS.items():
        for m in _find(v[4] if vi else v[3], t):
            key = (-m.start(), m.end() - m.start()) if vi else (m.end(), m.end() - m.start())
            if best is None or key > best[0]:
                best = (key, k, m.group(0))
    if not best:
        return None, False
    k, word = best[1], best[2]
    generic = (not vi) and ((k == "sneaker" and re.fullmatch(r"shoes?", word) is not None)
                            or (k == "handbag" and re.fullmatch(r"bags?", word) is not None))
    return k, generic


@dataclass
class Query:
    text: str
    kinds: set = field(default_factory=set)       # loại cụ thể khớp được
    group: str | None = None                       # nhóm chung ("áo", "giày"…) khi không có loại cụ thể
    product_type: str | None = None
    colors: set = field(default_factory=set)       # họ màu (OR)
    genders: set | None = None                     # giới tính chấp nhận (đã gồm Unisex khi phù hợp)
    labels: dict = field(default_factory=dict)     # mô tả tiếng Việt cho câu trả lời

    @property
    def structured(self) -> bool:
        return bool(self.kinds or self.group)


def parse_query(text: str) -> Query:
    q = _n(text)
    out = Query(text=text)
    # 1. loại cụ thể – cụm dài nhất trước, không chồng lấn
    spans: list[tuple[int, int]] = []
    cands = []
    for k, v in KINDS.items():
        for m in _find(v[4] + "|" + v[3], q):
            cands.append((m.end() - m.start(), m.start(), m.end(), k))
    for _, s, e, k in sorted(cands, key=lambda c: (-c[0], c[1])):
        if any(s < e2 and s2 < e for s2, e2 in spans):
            continue
        if k == "flipflop" and q[s:e] == "dép" and "sandal" not in out.kinds:
            out.kinds |= GROUP_KINDS["dep"]  # "dép" chung chung = sandal + dép lê
        else:
            out.kinds.add(k)
        spans.append((s, e))
    masked = q
    for s, e in spans:
        masked = masked[:s] + " " * (e - s) + masked[e:]
    # 2. nhóm chung (chỉ khi không có loại cụ thể)
    if not out.kinds:
        for pat, g, lab in GROUP_WORDS:
            if _find(pat, masked):
                out.group, out.kinds = g, set(GROUP_KINDS[g])
                out.labels["kind"] = lab
                break
    else:
        out.labels["kind"] = " / ".join(KINDS[k][5] for k in sorted(out.kinds))
    types = {KINDS[k][0] for k in out.kinds}
    out.product_type = types.pop() if len(types) == 1 else None
    # 3. màu (bỏ phần đã dùng cho loại – vd "quần bò", "áo da bò")
    rest = masked
    for pat, fam in VI_COLORS:
        if _find(pat, rest):
            out.colors.add(fam)
            rest = re.sub(rf"(?<!\w)(?:{pat})(?!\w)", " ", rest)
    if _find("xanh", rest):
        out.colors |= {"blue", "green"}
    for w in re.findall(r"[a-z]+(?: [a-z]+)?", rest):
        if w in COLOR_FAMILY and len(w) > 2:
            out.colors.add(COLOR_FAMILY[w])
    if out.colors:
        out.labels["color"] = " hoặc ".join(COLOR_NAME_VI.get(c, c) for c in sorted(out.colors))
    # 4. giới tính
    g = None
    for pat, gs in GENDER_WORDS:
        if _find(pat, rest):
            g = set(gs)
            break
    if g is None:
        has_m, has_f = bool(_find(r"nam|đàn ông|men|man", rest)), bool(_find(r"nữ|phụ nữ|đàn bà|con gái|women|woman|ladies", rest))
        if has_m and not has_f:
            g = {"Men"}
        elif has_f and not has_m:
            g = {"Women"}
    if g:
        out.labels["gender"] = {"Men": "nam", "Women": "nữ", "Boys": "bé trai", "Girls": "bé gái",
                                "Unisex": "unisex"}.get(next(iter(g)), "") if len(g) == 1 else "trẻ em"
        out.genders = g | ({"Unisex"} if g & {"Men", "Women"} else set())
    return out


COLOR_NAME_VI = {"black": "đen", "white": "trắng", "grey": "xám", "silver": "bạc", "red": "đỏ", "pink": "hồng",
                 "purple": "tím", "gold": "vàng gold", "yellow": "vàng", "orange": "cam", "brown": "nâu",
                 "beige": "be / kem", "multi": "nhiều màu", "blue": "xanh dương", "green": "xanh lá"}
GENDER_NAME_VI = {"Men": "nam", "Women": "nữ", "Unisex": "unisex", "Boys": "bé trai", "Girls": "bé gái"}


def _color_ok(fams: frozenset, want: set) -> bool:
    ok = set()
    for c in want:
        ok |= COLOR_ALIASES.get(c, {c})
    return bool(fams & ok)


_EN_COLORS = sorted(COLOR_FAMILY, key=len, reverse=True)


def title_colors(title: str | None) -> frozenset:
    """Họ màu ghi trong tiêu đề (EN: COLOR_FAMILY; VI: VI_COLORS) – rỗng nếu tiêu đề không nói màu."""
    t = _n(title)
    out = set()
    if _HAS_VI.search(t):
        for pat, fam in VI_COLORS:
            if fam != "multi" and _find(pat, t):
                out.add(fam)
                t = re.sub(rf"(?<!\w)(?:{pat})(?!\w)", " ", t)
        if _find("xanh", t):  # "xanh" trơn: đồ jean/bò/denim → xanh dương; còn lại không rõ → cả hai
            out |= {"blue"} if _find(r"jeans?|bò|denim", t) else {"blue", "green"}
        return frozenset(out)
    for c in _EN_COLORS:
        if c not in ("multi", "skin", "nude", "rose", "rust", "steel", "tan", "copper", "gold", "silver", "metallic")                 and _find(re.escape(c), t):
            out.add(COLOR_FAMILY[c])
            t = re.sub(rf"(?<!\w){re.escape(c)}(?!\w)", " ", t)
    return frozenset(out)


class PreciseSearcher:
    """Lọc cứng loại + màu + giới tính, xếp hạng TF-IDF (TextSearcher) + đa dạng hoá trong nhóm khớp."""

    def __init__(self, catalog: pd.DataFrame, use_article_type: bool = True, text: TextSearcher | None = None):
        self.ts = text or TextSearcher(catalog)
        d = self.ts.df
        arts = [(s.get("articleType") if isinstance(s, dict) else None) for s in d.get("specs", [None] * len(d))]
        if not use_article_type:
            arts = [None] * len(d)
        self.kinds = [product_kinds(t, a, s) for t, a, s in zip(d.title, arts, d.sub_category)]
        # màu: ưu tiên màu ghi trong tiêu đề (trường màu gốc FPI đôi khi sai: "Highlander Men Grey Shirt" có
        # baseColour = White); tiêu đề không nói màu → dùng trường màu của catalog
        self.fam = [tc or f for tc, f in zip((title_colors(t) for t in d.title), self.ts.fam)]
        base = self.ts._attrs()  # (sub_category, brand, họ màu, giới tính, tiêu đề) → đa dạng theo LOẠI CỤ THỂ + màu tiêu đề
        self._attrs = [("|".join(sorted(ks)), b, f, g, t) for ks, (_, b, _, g, t), f in zip(self.kinds, base, self.fam)]
        self.gender = d.gender.fillna("").to_numpy()
        self.in_scope = (d["in_scope"].fillna(1).astype(int).to_numpy() == 1) if "in_scope" in d else np.ones(len(d), bool)

    def _masks(self, q: Query, allowed: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        n = len(self.ts.df)
        kind = np.array([bool(ks & q.kinds) for ks in self.kinds]) if q.kinds else np.ones(n, bool)
        # SP chỉ biết nhóm (nhiều loại có thể) khớp kém hơn SP biết chắc loại → xếp sau (điểm ×0,9)
        color = np.array([_color_ok(f, q.colors) for f in self.fam]) if q.colors else np.ones(n, bool)
        gender = np.isin(self.gender, list(q.genders)) if q.genders else np.ones(n, bool)
        scope = self.in_scope if allowed is None else (self.in_scope & allowed)
        return kind & scope, color, gender

    def _rank(self, q: Query, mask: np.ndarray, k: int, exclude: set[int] = frozenset()) -> list[int]:
        if not mask.any() or k <= 0:
            return []
        qn = _n(q.text)
        sims = (self.ts.X @ self.ts.vec.transform([qn]).T).toarray().ravel()
        certain = np.array([len(ks) == 1 for ks in self.kinds])
        score = sims + 0.01 + 0.02 * certain  # mọi SP khớp bộ lọc đều > 0 kể cả khi TF-IDF = 0
        if q.kinds and len(q.kinds) < len(KINDS):
            score = np.where(certain, score, score * 0.9)
        m = mask.copy()
        if exclude:
            m[list(exclude)] = False
        self._last_score = score
        return self.ts.diversify(np.where(m, score, -np.inf), min(k, int(m.sum())), attrs=self._attrs)

    def search_with_info(self, text: str, k: int = 10, allowed_ids: set[str] | None = None,
                         max_related: int | None = None) -> tuple[list[dict], dict]:
        """`allowed_ids`: chỉ tìm trong tập SP này (vd 1 bộ sưu tập); `max_related`: trần số SP gợi ý khác màu."""
        q = parse_query(text)
        allowed = None if allowed_ids is None else self.ts.df.product_id.isin(allowed_ids).to_numpy()
        info = {"kinds": sorted(q.kinds), "group": q.group, "colors": sorted(q.colors),
                "genders": sorted(q.genders or []), "labels": q.labels, "structured": q.structured}
        if not q.structured and not q.colors and not q.genders:  # không nhận ra loại/màu/giới tính → TF-IDF thuần
            m = self.in_scope if allowed is None else (self.in_scope & allowed)
            sims = (self.ts.X @ self.ts.vec.transform([_n(text)]).T).toarray().ravel()
            score = np.where(m & (sims > 0), sims, -np.inf)
            idx = self.ts.diversify(score, min(k, int(np.isfinite(score).sum())), attrs=self._attrs)
            info.update(n_exact=len(idx), n_related=0, relaxed=None)
            return [self._hit(i, "text", float(score[i]), q) for i in idx], info
        kind, color, gender = self._masks(q, allowed)
        exact = kind & color & gender
        idx = self._rank(q, exact, k)
        scores = {i: float(self._last_score[i]) for i in idx}
        info["n_exact_total"] = int(exact.sum())
        match = ["exact"] * len(idx)
        relaxed = None
        if len(idx) < k and q.colors:  # bổ sung CÙNG LOẠI, cùng giới tính, khác màu
            room = k - len(idx) if max_related is None else min(k - len(idx), max_related)
            more = self._rank(q, kind & gender & ~color, room, set(idx))
            scores.update({i: float(self._last_score[i]) for i in more})
            if more:
                relaxed = "color"
            idx += more
            match += ["related"] * len(more)
        if not idx and q.genders:  # vẫn trống → cùng loại, bỏ giới tính
            idx = self._rank(q, kind & color, k)
            scores = {i: float(self._last_score[i]) for i in idx}
            match = ["related"] * len(idx)
            relaxed = "gender" if idx else None
        info.update(n_exact=match.count("exact"), n_related=match.count("related"), relaxed=relaxed)
        return [self._hit(i, m, scores.get(i, 0.0), q) for i, m in zip(idx, match)], info

    def search(self, text: str, k: int = 10) -> list[dict]:
        return self.search_with_info(text, k)[0]

    def match_labels(self, i: int, q: Query | None, match: str) -> list[str]:
        """Nhãn khớp cho UI thay cho điểm TF-IDF (điểm chỉ dùng để xếp thứ tự, không phải "mức phù hợp")."""
        if q is None or match == "text":
            return ["khớp từ khoá"]
        out = []
        ks = self.kinds[i]
        if q.kinds:
            hit = sorted(ks & q.kinds) or sorted(ks)
            out.append("✓ " + " / ".join(KINDS[k][5] for k in hit[:2]))
        fams = self.fam[i]
        cname = ", ".join(COLOR_NAME_VI.get(c, c) for c in sorted(fams)) or "không rõ màu"
        if q.colors:
            out.append(("✓ " if _color_ok(fams, q.colors) else "⚠ khác màu: ") + cname)
        g = self.gender[i]
        if q.genders:
            out.append(("✓ " if g in q.genders else "⚠ ") + GENDER_NAME_VI.get(g, g or "?"))
        return out

    def _hit(self, i: int, match: str, score: float = 0.0, q: Query | None = None) -> dict:
        """`score` = điểm TF-IDF chỉ để XẾP THỨ TỰ trong nhóm đã lọc (giữ cho hợp đồng API, UI không hiển thị);
        `match_labels` = nhãn khớp loại / màu / giới tính để hiển thị."""
        r = self.ts.df.iloc[i]
        return {"product_id": r.product_id, "title": r.title, "price": None if pd.isna(r.price) else r.price,
                "score": round(score, 6), "image": (r.image_paths or [None])[0], "product_type": r.product_type,
                "sub_category": r.sub_category, "colors": list(r.colors or []), "gender": r.gender,
                "sizes": list(r.sizes or []), "kind": sorted(self.kinds[i]), "match": match,
                "match_labels": self.match_labels(i, q, match), "score_kind": "text_rank"}


def describe(info: dict) -> str:
    """Câu trả lời tiếng Việt nói rõ bao nhiêu SP khớp đúng và phần nào là gợi ý nới điều kiện."""
    lab = info.get("labels", {})
    what = " ".join(x for x in [lab.get("kind", "sản phẩm"), (f"màu {lab['color']}" if lab.get("color") else ""),
                                (f"cho {lab['gender']}" if lab.get("gender") else "")] if x)
    ne, nr = info.get("n_exact", 0), info.get("n_related", 0)
    if not info.get("structured") and not lab.get("color") and not lab.get("gender"):
        return f"Mình tìm được {ne} sản phẩm liên quan." if ne else \
            "Mình chưa tìm thấy sản phẩm phù hợp. Bạn thử nói rõ loại (áo khoác, quần jean, giày cao gót…), màu, nam/nữ nhé."
    if ne and not nr:
        tot = info.get("n_exact_total", ne)
        return f"Có {tot} {what} trong cửa hàng" + (f", đây là {ne} sản phẩm tiêu biểu." if tot > ne else ".")
    if ne and nr:
        return (f"Cửa hàng chỉ có {ne} {what}. Mình gợi ý thêm {nr} sản phẩm cùng loại nhưng khác màu "
                f"(đánh dấu *gợi ý*).")
    if nr:
        why = "khác màu" if info.get("relaxed") == "color" else "không đúng giới tính bạn chọn"
        return f"Cửa hàng chưa có {what}. Dưới đây là {nr} sản phẩm cùng loại nhưng {why}."
    return f"Cửa hàng chưa có {what}."
