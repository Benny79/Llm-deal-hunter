"""Config lives outside the app folder, so updates never touch your keys."""
import copy
import json
import os
from pathlib import Path

APP = "llm-deal-hunter"
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / APP
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / APP
CONFIG_PATH = CONFIG_DIR / "config.json"
SEEN_PATH = DATA_DIR / "seen.json"

JUNK_WORDS = ["for parts", "not working", "broken", "repair", "untested", "empty box",
              "box only", "shroud only", "bracket only", "fan only", "cooler only"]

DEFAULT_SEARCHES = [
    {
        "name": "Tesla P40 24GB", "enabled": True, "kind": "gpu",
        "query": "Tesla P40 24GB",
        "great": 300, "max": 400,
        "must_match": [r"\bp40\b"],
        "reject_words": JUNK_WORDS + ["p4 ", "p4,", "cable", "adapter", "fan kit", "cooling kit",
                                      "3d printed", "duct"],   # accessories have their own searches
    },
    {
        "name": "Tesla V100 16GB", "enabled": False, "kind": "gpu",
        "query": "Tesla V100 16GB PCIe",
        "great": 300, "max": 400,
        "must_match": [r"\bv100\b"],
        "reject_words": JUNK_WORDS + ["sxm2", "sxm"],
    },
    {
        "name": "HP Z440", "enabled": True, "kind": "workstation",
        "query": "HP Z440 workstation",
        "great": 450, "max": 700, "min_ram_gb": 16,
        "must_match": [r"\bz440\b"], "reject_words": JUNK_WORDS,
    },
    {
        "name": "HP Z640", "enabled": True, "kind": "workstation",
        "query": "HP Z640 workstation",
        "great": 450, "max": 700, "min_ram_gb": 16,
        "must_match": [r"\bz640\b"], "reject_words": JUNK_WORDS,
    },
    {
        "name": "Dell Precision T7810", "enabled": True, "kind": "workstation",
        "query": "Dell Precision T7810",
        "great": 450, "max": 700, "min_ram_gb": 16,
        "must_match": [r"\b(t)?7810\b"], "reject_words": JUNK_WORDS,
    },
    {
        "name": "Dell Precision T7820", "enabled": True, "kind": "workstation",
        "query": "Dell Precision T7820",
        "great": 550, "max": 800, "min_ram_gb": 16,
        "must_match": [r"\b(t)?7820\b"], "reject_words": JUNK_WORDS,
    },
    {
        "name": "Tesla M40 24GB", "enabled": True, "kind": "gpu", "vram_gb": 24,
        "query": "Tesla M40 24GB",
        "great": 170, "max": 260,
        "must_match": [r"\bm40\b", r"24\s?gb"],
        "reject_words": JUNK_WORDS + ["12gb", "cable", "adapter", "fan kit", "cooling kit", "3d printed", "duct"],
        "note": "Maxwell: older and slower than a P40, same 24GB, same 8-pin EPS power and passive cooling",
    },
    {
        "name": "Tesla P100 16GB", "enabled": True, "kind": "gpu", "vram_gb": 16,
        "query": "Tesla P100 16GB PCIe",
        "great": 150, "max": 240,
        "must_match": [r"\bp100\b"],
        "reject_words": JUNK_WORDS + ["sxm2", "sxm", "12gb", "cable", "adapter", "fan kit", "cooling kit",
                                      "3d printed", "duct"],
        "note": "only 16GB (models over about 14B won't fit); much faster memory than a P40",
    },
    {
        "name": "P40 EPS power adapter", "enabled": True, "kind": "part",
        "query": "Tesla P40 PCIe to EPS 8 pin power cable adapter",
        "great": 15, "max": 25,
        "must_match": [r"\b(p40|tesla|k80|m40|p100)\b", r"eps|cpu|8.?pin"],
        "reject_words": ["for parts", "not working", "broken"],
        "note": "check direction: PCIe female (from the PSU) to EPS/CPU 8-pin male (into the card)",
    },
    {
        "name": "P40 blower fan kit", "enabled": True, "kind": "part",
        "query": "Tesla P40 cooling fan blower shroud kit",
        "great": 20, "max": 40,
        "must_match": [r"\b(p40|tesla|m40|k80|p100)\b", r"fan|blower|cooler|cooling|shroud|duct"],
        "reject_words": ["for parts", "not working", "broken"],
        "note": "check it fits a P40 (10.5in card, dual slot) and has a fan header or Molex lead",
    },
    {
        "name": "Cheap display card", "enabled": True, "kind": "part",
        "query": "Radeon HD 5450 graphics card",
        "great": 10, "max": 22,
        "must_match": [r"radeon|hd ?5450|r5 230|hd ?6450|hd ?7350"],
        "reject_words": ["for parts", "not working", "broken", "untested"],
        "note": "only needed for the install; it uses the built-in Linux driver, so it won't clash with the P40's",
    },
]

DEFAULTS = {
    "ebay_app_id": "",
    "ebay_cert_id": "",
    "telegram_token": "",
    "telegram_chat_id": "",
    "desktop_notify": True,
    "interval_minutes": 10,
    "min_feedback_pct": 98.0,
    "country": "US",
    "include_auctions": True,
    "alert_max_per_scan": 8,      # most individual alerts sent per scan; the rest get one summary
    "alert_min_value": 60,        # a deal also alerts if its Value score is at least this (GREAT always does)
    "check_updates_on_start": True,
    "update_repo": "Benny79/llm-deal-hunter",
    "update_branch": "main",
    "github_token": "",
    "searches": DEFAULT_SEARCHES,
}


# Searches that shipped before the "known_defaults" list existed.
_ORIGINAL_DEFAULTS = ["Tesla P40 24GB", "Tesla V100 16GB", "HP Z440", "HP Z640",
                      "Dell Precision T7810", "Dell Precision T7820"]


def _merge_new_defaults(cfg: dict, from_file: bool) -> None:
    """Add default searches that shipped after the user's config was saved, once each.
    A search the user deleted stays deleted, because its name is already in known_defaults."""
    known = set(cfg.get("known_defaults") or (_ORIGINAL_DEFAULTS if from_file else []))
    have = {s.get("name") for s in cfg["searches"]}
    for d in DEFAULT_SEARCHES:
        if d["name"] not in known and d["name"] not in have:
            cfg["searches"].append(copy.deepcopy(d))
        known.add(d["name"])
    cfg["known_defaults"] = sorted(known)


def load(path: Path = CONFIG_PATH) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    from_file = False
    try:
        cfg.update(json.loads(Path(path).read_text()))
        from_file = True
    except FileNotFoundError:
        pass
    except json.JSONDecodeError as e:
        raise SystemExit(f"Config file is not valid JSON ({path}): {e}")
    _merge_new_defaults(cfg, from_file)
    return cfg


def save(cfg: dict, path: Path = CONFIG_PATH) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2))
    os.chmod(tmp, 0o600)  # holds API keys
    tmp.replace(path)


def has_ebay_keys(cfg: dict) -> bool:
    return bool(cfg.get("ebay_app_id") and cfg.get("ebay_cert_id"))


def has_telegram(cfg: dict) -> bool:
    return bool(cfg.get("telegram_token") and cfg.get("telegram_chat_id"))
