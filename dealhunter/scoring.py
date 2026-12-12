"""Turns a raw eBay item into a Deal (or None) using the shopping checklist."""
import re
from dataclasses import dataclass, field


@dataclass
class Deal:
    item_id: str
    search: str
    title: str
    price: float
    shipping: float
    total: float
    url: str
    seller: str
    feedback_pct: float | None
    feedback_score: int | None
    country: str
    condition: str
    buying: list
    ends: str
    rating: str          # "GREAT" or "FAIR"
    score: int
    flags: list = field(default_factory=list)
    image: str = ""      # thumbnail URL from eBay ("demo:gpu" / "demo:pc" in demo mode)


def _image(item: dict) -> str:
    img = (item.get("image") or {}).get("imageUrl")
    if not img:
        thumbs = item.get("thumbnailImages") or [{}]
        img = thumbs[0].get("imageUrl")
    return img or ""


def _num(v, default=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


_RAM_PATTERNS = [
    re.compile(r"(\d{1,3})\s?gb\s*(?:ddr\d|ram|ecc|memory|reg)", re.I),
    re.compile(r"(?:ram|memory)\s*[:\-]?\s*(\d{1,3})\s?gb", re.I),
]


def parse_ram_gb(title: str) -> int | None:
    best = None
    for pat in _RAM_PATTERNS:
        for m in pat.finditer(title):
            n = int(m.group(1))
            if n >= 4:
                best = max(best or 0, n)
    return best


def evaluate(item: dict, search: dict, cfg: dict) -> Deal | None:
    title = item.get("title", "") or ""
    low = title.lower()

    if any(w.lower() in low for w in search.get("reject_words", [])):
        return None
    if not all(re.search(p, low) for p in search.get("must_match", [])):
        return None

    country = ((item.get("itemLocation") or {}).get("country") or "").upper()
    want = (cfg.get("country") or "").upper()
    if want and country and country != want:
        return None

    buying = item.get("buyingOptions") or []
    if not cfg.get("include_auctions", True) and buying == ["AUCTION"]:
        return None

    seller = item.get("seller") or {}
    pct = seller.get("feedbackPercentage")
    pct = _num(pct, None) if pct not in (None, "") else None
    if pct is not None and pct < _num(cfg.get("min_feedback_pct"), 0):
        return None

    price = _num((item.get("price") or {}).get("value"))
    ship = 0.0
    opts = item.get("shippingOptions") or []
    if opts:
        ship = _num((opts[0].get("shippingCost") or {}).get("value"))
    total = price + ship
    if price <= 0 or total > search["max"]:
        return None

    flags = []
    if pct is None:
        flags.append("seller feedback unknown, check it")
    if "AUCTION" in buying:
        flags.append("auction: price is the current bid")
    if search.get("kind") == "gpu" and "24gb" not in low.replace(" ", ""):
        if "p40" in low:
            flags.append("24GB not stated, confirm it's the 24GB card")
    if search.get("kind") == "workstation":
        ram = parse_ram_gb(title)
        need = search.get("min_ram_gb")
        if ram is None:
            flags.append("RAM not stated, ask the seller")
        elif need and ram < need:
            flags.append(f"only {ram}GB RAM (want {need}GB+)")
        flags.append("check PSU wattage and 8-pin plugs")

    rating = "GREAT" if total <= search["great"] else "FAIR"
    score = int(max(0, min(100, 100 * (1 - total / search["max"]))))
    if rating == "GREAT":
        score = min(100, score + 5)
    if search.get("kind") == "workstation":
        # a cheap box with too little RAM isn't a great deal
        ram = parse_ram_gb(title)
        if ram is None:
            score -= 10
        elif search.get("min_ram_gb") and ram < search["min_ram_gb"]:
            score -= 20
            rating = "FAIR"
        score = max(0, score)
    if pct is not None and pct >= 99.5:
        score = min(100, score + 3)

    fb_score = seller.get("feedbackScore")
    return Deal(
        item_id=str(item.get("itemId", "")), search=search["name"], title=title,
        price=price, shipping=ship, total=total, url=item.get("itemWebUrl", ""),
        seller=seller.get("username", "?"), feedback_pct=pct,
        feedback_score=int(fb_score) if str(fb_score).isdigit() else None,
        country=country or "?", condition=item.get("condition", "") or "",
        buying=buying, ends=item.get("itemEndDate", "") or "",
        rating=rating, score=score, flags=flags, image=_image(item),
    )
