"""Scan logic that returns data instead of printing, so the window can use it."""
import time
from dataclasses import dataclass, field

from . import ebay, notify, scoring
from .app import is_new, load_seen, save_seen


@dataclass
class ScanResult:
    deals: list = field(default_factory=list)   # every match, best score first
    new: list = field(default_factory=list)     # matches not alerted before
    errors: list = field(default_factory=list)


def run_scan(cfg: dict, client, alerts: bool = True, progress=lambda i, n, msg: None) -> ScanResult:
    """One pass over every enabled search; progress(step, total, message) is called as it goes."""
    searches = [s for s in cfg["searches"] if s.get("enabled", True)]
    total = len(searches) + 2
    res = ScanResult()
    found = {}
    for i, s in enumerate(searches):
        progress(i, total, f"Searching: {s['name']}")
        try:
            items = client.search(s["query"], s["max"], cfg.get("country", "US"))
        except ebay.EbayError as e:
            if "keys" in str(e):
                raise
            res.errors.append(f"{s['name']}: {e}")
            continue
        for it in items:
            d = scoring.evaluate(it, s, cfg)
            if d and (d.item_id not in found or d.total < found[d.item_id].total):
                found[d.item_id] = d

    progress(len(searches), total, "Checking what's new")
    seen = load_seen() if alerts else {}
    res.deals = sorted(found.values(), key=lambda d: -d.score)
    res.new = [d for d in res.deals if is_new(d, seen)]

    if alerts and res.new:
        progress(len(searches) + 1, total, f"Sending {len(res.new)} alert(s)")
        for d in res.new:
            res.errors.extend(notify.send_alert(cfg, d))
            seen[d.item_id] = {"total": d.total, "ts": time.time()}
        save_seen(seen)
    progress(total, total, f"{len(res.deals)} matches, {len(res.new)} new")
    return res
