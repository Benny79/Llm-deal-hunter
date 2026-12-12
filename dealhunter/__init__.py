"""LLM Deal Hunter: watches eBay for cheap Tesla GPUs and used workstations."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def get_version() -> str:
    try:
        return (ROOT / "VERSION").read_text().strip()
    except OSError:
        return "0.0.0"


__version__ = get_version()
