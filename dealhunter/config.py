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
        "reject_words": JUNK_WORDS + ["p4 ", "p4,"],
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


def load(path: Path = CONFIG_PATH) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    try:
        cfg.update(json.loads(Path(path).read_text()))
    except FileNotFoundError:
        pass
    except json.JSONDecodeError as e:
        raise SystemExit(f"Config file is not valid JSON ({path}): {e}")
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
