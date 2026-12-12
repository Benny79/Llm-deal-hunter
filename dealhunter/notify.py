"""Alerts: Telegram, desktop notification (notify-send) and console text."""
import json
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request

from .scoring import Deal


def format_deal(d: Deal, color: bool = False) -> str:
    icon = "GREAT" if d.rating == "GREAT" else "FAIR "
    ship = "free ship" if d.shipping == 0 else f"+${d.shipping:.0f} ship"
    fb = f"{d.feedback_pct:g}%" if d.feedback_pct is not None else "?"
    kind = "auction" if "AUCTION" in d.buying else "buy now"
    lines = [
        f"[{icon}] ${d.total:.0f} total (${d.price:.0f}, {ship}) - {kind}",
        d.title,
        f"{d.search} | seller {d.seller} ({fb}) | {d.country} | {d.condition}",
        f"Value {d.value}/100 (price {d.price_pts}, specs {d.spec})",
    ]
    if d.ends and "AUCTION" in d.buying:
        lines.append(f"ends {d.ends}")
    for f in d.flags:
        lines.append(f"  ! {f}")
    lines.append(d.url)
    return "\n".join(lines)


def _tg(token: str, method: str, data: dict | None = None, timeout: int = 15) -> dict:
    url = f"https://api.telegram.org/bot{token.strip()}/{method}"
    body = urllib.parse.urlencode(data or {}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=timeout) as r:
            res = json.load(r)
    except urllib.error.HTTPError as e:
        try:
            res = json.load(e)
        except Exception:
            raise RuntimeError(f"Telegram error {e.code}")
    except Exception as e:
        raise RuntimeError(f"Couldn't reach Telegram: {e}")
    if not res.get("ok"):
        desc = res.get("description", "unknown error")
        if "Unauthorized" in desc:
            desc = "the bot token is wrong (Unauthorized)"
        elif "chat not found" in desc:
            desc = "chat not found: message your bot first, then use 'Find my chat ID'"
        raise RuntimeError(f"Telegram said: {desc}")
    return res["result"]


def telegram_check(token: str) -> str:
    return _tg(token, "getMe").get("username", "?")


def telegram_find_chats(token: str) -> list:
    seen, out = set(), []
    for u in _tg(token, "getUpdates"):
        msg = u.get("message") or u.get("channel_post") or {}
        chat = msg.get("chat") or {}
        if chat.get("id") and chat["id"] not in seen:
            seen.add(chat["id"])
            name = chat.get("first_name") or chat.get("title") or chat.get("username") or "chat"
            out.append((chat["id"], name))
    return out


def telegram_send(token: str, chat_id: str, text: str) -> None:
    _tg(token, "sendMessage", {"chat_id": chat_id, "text": text,
                               "disable_web_page_preview": "false"})


def desktop_notify(title: str, body: str) -> bool:
    exe = shutil.which("notify-send")
    if not exe:
        return False
    try:
        subprocess.run([exe, "-a", "LLM Deal Hunter", title, body], timeout=5, check=False)
        return True
    except Exception:
        return False


def send_alert(cfg: dict, deal: Deal) -> list:
    """Sends to every enabled channel. Returns a list of error strings."""
    errors = []
    text = format_deal(deal)
    if cfg.get("telegram_token") and cfg.get("telegram_chat_id"):
        try:
            telegram_send(cfg["telegram_token"], cfg["telegram_chat_id"], text)
        except RuntimeError as e:
            errors.append(str(e))
    if cfg.get("desktop_notify", True):
        desktop_notify(f"{deal.rating} deal: ${deal.total:.0f}", deal.title)
    return errors


def send_text(cfg: dict, title: str, body: str) -> list:
    """A plain message (used for the "and N more" summary). Returns a list of error strings."""
    errors = []
    if cfg.get("telegram_token") and cfg.get("telegram_chat_id"):
        try:
            telegram_send(cfg["telegram_token"], cfg["telegram_chat_id"], f"{title}\n{body}")
        except RuntimeError as e:
            errors.append(str(e))
    if cfg.get("desktop_notify", True):
        desktop_notify(title, body)
    return errors
