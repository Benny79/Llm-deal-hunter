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
    spec: int = 0         # 0-100, how close the listing is to the ideal specs
    spec_notes: list = field(default_factory=list)
    price_pts: int = 0    # 0-100, 85+ means at or under your "great" price
    value: int = 0        # 0-100, half price points and half spec match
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


def price_points(total: float, great: float, maximum: float) -> int:
    """85-100 at or under your great price, falling to 0 at your never-above limit."""
    if total <= great:
        return round(85 + 15 * (1 - total / great))
    if maximum <= great:
        return 0
    return round(max(0.0, 85 * (maximum - total) / (maximum - great)))


def combined_value(price_pts: int, spec: int) -> int:
    return round((price_pts + spec) / 2)


UNKNOWN = 0.4   # a spec the seller didn't state earns 40%, and is listed as "not stated"


def spec_match(title: str, kind: str, min_ram_gb: int = 16, vram_gb: int = 24) -> tuple:
    """How close a listing is to the ideal build, 0-100, plus a line per criterion.

    Ideal workstation: 32GB+ RAM (16GB is the floor when the model fits in VRAM), dual-socket Xeon v4 or Scalable, 900W+ PSU, SSD.
    Ideal GPU: Tesla P40 stating 24GB, cooling fitted, tested.
    A spec that isn't in the title gets partial credit, because sellers often leave things out."""
    low = title.lower()
    rows = []   # (label, weight, fraction 0-1, text)

    def add(label, weight, frac, text):
        rows.append((label, weight, frac, text))

    if kind == "gpu":
        stated = re.search(rf"\b{vram_gb}\s?gb", low)
        frac = 1.0 if vram_gb >= 24 else vram_gb / 24
        if stated:
            add("Memory", 50, frac, f"{vram_gb}GB stated" + ("" if vram_gb >= 24 else " (24GB is ideal)"))
        else:
            add("Memory", 50, UNKNOWN, f"{vram_gb}GB not stated")
        cool = re.search(r"\b(fan|blower|cooler|cooled|shroud)\b", low)
        add("Cooling", 25, 1.0 if cool else UNKNOWN, "cooling fitted" if cool else "cooling not stated")
        tested = re.search(r"\b(tested|working|works)\b", low)
        add("Tested", 25, 1.0 if tested else UNKNOWN, "tested" if tested else "not stated as tested")
    elif kind == "part":
        fit = re.search(r"\b(p40|tesla|hd ?5450|r5 230|hd ?6450|hd ?7350)\b", low)
        add("Fit", 60, 1.0 if fit else UNKNOWN, "named for the right card" if fit else "fit not stated")
        new = re.search(r"\bnew\b", low)
        add("Condition", 40, 1.0 if new else 0.6, "new" if new else "used or not stated")
    else:
        ram = parse_ram_gb(title)
        if ram is None:
            add("RAM", 40, UNKNOWN, "RAM not stated")
        elif ram >= 32:
            add("RAM", 40, 1.0, f"{ram}GB RAM")
        elif ram >= min_ram_gb:
            add("RAM", 40, 0.6, f"{ram}GB RAM (32GB is ideal)")
        else:
            add("RAM", 40, 0.15, f"{ram}GB RAM (too little)")

        if re.search(r"\bgold\b|\bsilver\b|\bplatinum\b|\b[68]\d{3}\b.*\b(?:xeon|cpu)\b|e5-26\d{2}\s?v4|2[0-9]{3}\s?v4", low):
            add("CPU", 25, 1.0, "Broadwell Xeon or newer")
        elif re.search(r"e5-26\d{2}\s?v3|2[0-9]{3}\s?v3", low):
            add("CPU", 25, 0.8, "Haswell Xeon (v3)")
        elif re.search(r"e5-16\d{2}|\bv2\b|e3-", low):
            add("CPU", 25, 0.5, "single-socket or older CPU")
        else:
            add("CPU", 25, UNKNOWN, "CPU not stated")

        w = re.search(r"(\d{3,4})\s?w\b", low)
        if w:
            watts = int(w.group(1))
            add("PSU", 20, 1.0 if watts >= 900 else 0.75 if watts >= 700 else 0.5, f"{watts}W PSU")
        else:
            add("PSU", 20, UNKNOWN, "PSU not stated")

        if re.search(r"no (hdd|ssd|drive|storage)", low):
            add("Storage", 15, 0.3, "no drive")
        elif re.search(r"ssd|nvme|m\.2", low):
            add("Storage", 15, 1.0, "SSD included")
        elif re.search(r"hdd|\d\s?tb|sata", low):
            add("Storage", 15, 0.6, "hard drive only")
        else:
            add("Storage", 15, UNKNOWN, "storage not stated")

    total_w = sum(r[1] for r in rows)
    pct = round(100 * sum(r[1] * r[2] for r in rows) / total_w)
    notes = [f"{r[0]}: {r[3]} ({round(100 * r[2])}%)" for r in rows]
    return pct, notes


def evaluate_why(item: dict, search: dict, cfg: dict) -> tuple:
    """Returns (Deal, "") for a keeper, or (None, reason) for a rejected listing."""
    title = item.get("title", "") or ""
    low = title.lower()

    if any(w.lower() in low for w in search.get("reject_words", [])):
        return None, "junk word in title"
    if not all(re.search(p, low) for p in search.get("must_match", [])):
        return None, "wrong model"

    country = ((item.get("itemLocation") or {}).get("country") or "").upper()
    want = (cfg.get("country") or "").upper()
    if want and country and country != want:
        return None, "outside your country"

    buying = item.get("buyingOptions") or []
    if not cfg.get("include_auctions", True) and buying == ["AUCTION"]:
        return None, "auction"

    seller = item.get("seller") or {}
    pct = seller.get("feedbackPercentage")
    pct = _num(pct, None) if pct not in (None, "") else None
    if pct is not None and pct < _num(cfg.get("min_feedback_pct"), 0):
        return None, "low seller feedback"

    price = _num((item.get("price") or {}).get("value"))
    ship = 0.0
    opts = item.get("shippingOptions") or []
    if opts:
        ship = _num((opts[0].get("shippingCost") or {}).get("value"))
    total = price + ship
    if price <= 0 or total > search["max"]:
        return None, "over your max price"

    flags = []
    if pct is None:
        flags.append("seller feedback unknown, check it")
    if "AUCTION" in buying:
        flags.append("auction: price is the current bid")
    if search.get("kind") == "gpu" and "24gb" not in low.replace(" ", ""):
        if "p40" in low or "m40" in low:
            flags.append("24GB not stated, confirm it's the 24GB card")
    if search.get("kind") == "workstation":
        ram = parse_ram_gb(title)
        need = search.get("min_ram_gb")
        if ram is None:
            flags.append("RAM not stated, ask the seller")
        elif need and ram < need:
            flags.append(f"only {ram}GB RAM (want {need}GB+)")
        flags.append("ask the seller for PSU wattage: need 700W+ with two 6-pin PCIe cables (one P40 only); "
                     "turn on Above 4G decoding in BIOS")

    if search.get("note"):
        flags.append(search["note"])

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

    spec = spec_match(title + " " + (item.get("condition") or ""), search.get("kind", "workstation"),
                      search.get("min_ram_gb") or 16,
                      search.get("vram_gb") or 24)
    pp = price_points(total, search["great"], search["max"])
    fb_score = seller.get("feedbackScore")
    deal = Deal(
        item_id=str(item.get("itemId", "")), search=search["name"], title=title,
        price=price, shipping=ship, total=total, url=item.get("itemWebUrl", ""),
        seller=seller.get("username", "?"), feedback_pct=pct,
        feedback_score=int(fb_score) if str(fb_score).isdigit() else None,
        country=country or "?", condition=item.get("condition", "") or "",
        buying=buying, ends=item.get("itemEndDate", "") or "",
        rating=rating, score=score, flags=flags, image=_image(item),
        spec=spec[0], spec_notes=spec[1], price_pts=pp, value=combined_value(pp, spec[0]),
    )
    return deal, ""


def evaluate(item: dict, search: dict, cfg: dict) -> Deal | None:
    return evaluate_why(item, search, cfg)[0]
