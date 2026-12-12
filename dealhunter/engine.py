"""Scan logic that returns data instead of printing, so the window can use it."""
import time
from collections import Counter
from dataclasses import dataclass, field

from . import ebay, notify, scoring
from .app import is_new, load_seen, save_seen


@dataclass
class ScanResult:
    deals: list = field(default_factory=list)   # every match, best score first
    new: list = field(default_factory=list)     # matches not alerted before
    errors: list = field(default_factory=list)
    cancelled: bool = False


def pick_alerts(cfg: dict, new: list) -> list:
    """Which new deals deserve their own alert: Great-rated or a high Value score, best first, capped."""
    want = [d for d in new if d.rating == "GREAT" or d.value >= cfg.get("alert_min_value", 60)]
    want.sort(key=lambda d: -d.value)
    return want[:max(1, int(cfg.get("alert_max_per_scan", 8)))]


def run_scan(cfg: dict, client, alerts: bool = True, progress=lambda i, n, msg: None,
             log=lambda msg: None, cancel=lambda: False) -> ScanResult:
    """One pass over every enabled search.

    progress(step, total, message) drives the progress bar, log(line) gets a running commentary,
    and cancel() is polled between requests, listings and alerts so a scan can be stopped.
    """
    started = time.time()
    searches = [s for s in cfg["searches"] if s.get("enabled", True)]
    n = len(searches)
    res = ScanResult()
    found = {}
    log(f"Scanning {n} search(es). Alerts are {'on' if alerts else 'off'}.")
    for i, s in enumerate(searches):
        if cancel():
            res.cancelled = True
            break
        progress(i, n + 2, f"Searching {s['name']} ({i + 1}/{n}), waiting for eBay")
        log(f"[{i + 1}/{n}] {s['name']}: asking eBay for \"{s['query']}\" up to ${s['max']:g}")
        t0 = time.time()
        try:
            items = client.search(s["query"], s["max"], cfg.get("country", "US"))
        except ebay.EbayError as e:
            if "keys" in str(e):
                raise
            res.errors.append(f"{s['name']}: {e}")
            log(f"    failed after {time.time() - t0:.1f}s: {e}")
            continue
        log(f"    eBay returned {len(items)} listing(s) in {time.time() - t0:.1f}s")
        kept, why = 0, Counter()
        for it in items:
            if cancel():
                res.cancelled = True
                break
            d, reason = scoring.evaluate_why(it, s, cfg)
            if d:
                kept += 1
                if d.item_id not in found or d.total < found[d.item_id].total:
                    found[d.item_id] = d
            else:
                why[reason] += 1
        dropped = ", ".join(f"{c} {r}" for r, c in why.most_common()) or "none"
        if res.cancelled:
            log(f"    stopped part-way through this search (kept {kept} so far)")
            break
        log(f"    kept {kept}; dropped: {dropped}")

    progress(n, n + 2, "Checking what's new")
    seen = load_seen() if alerts else {}
    res.deals = sorted(found.values(), key=lambda d: -d.score)
    res.new = [d for d in res.deals if is_new(d, seen)]
    log(f"{len(res.deals)} unique match(es), {len(res.new)} not seen before.")

    if res.cancelled:
        log("Stopped by you. No alerts were sent; what was found so far is shown.")
        return res

    if alerts and res.new:
        picks = pick_alerts(cfg, res.new)
        extra = len(res.new) - len(picks)
        total = n + 1 + len(picks)
        log(f"Sending {len(picks)} alert(s)" + (f" and one summary for {extra} more." if extra and picks else "."))
        alerted = []
        for k, d in enumerate(picks):
            if cancel():
                res.cancelled = True
                break
            progress(n + 1 + k, total, f"Alert {k + 1}/{len(picks)}: ${d.total:.0f} {d.title[:40]}")
            t0 = time.time()
            errs = notify.send_alert(cfg, d)
            res.errors.extend(errs)
            alerted.append(d)
            log(f"    alert {k + 1}/{len(picks)} ${d.total:.0f} {d.title[:50]} "
                + (f"problem: {errs[0]}" if errs else f"sent in {time.time() - t0:.1f}s"))
        if not res.cancelled:
            if extra > 0 and picks:
                res.errors.extend(notify.send_text(
                    cfg, f"{extra} more new listing(s)", "Open LLM Deal Hunter to see the rest."))
            alerted = res.new       # everything new counts as seen, so it won't alert again
        else:
            log("Stopped by you during alerts. Unsent deals will alert on the next scan.")
        for d in alerted:
            seen[d.item_id] = {"total": d.total, "ts": time.time()}
        save_seen(seen)
        progress(total, total, f"{len(res.deals)} matches, {len(res.new)} new")
    else:
        progress(n + 2, n + 2, f"{len(res.deals)} matches, {len(res.new)} new")
    log(f"Done in {time.time() - started:.1f}s.")
    return res
