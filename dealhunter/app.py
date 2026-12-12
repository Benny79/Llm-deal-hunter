"""Command line app: menu, scan, watch, setup, update."""
import argparse
import getpass
import json
import os
import sys
import time

from . import config, ebay, notify, scoring, updater, get_version
from .ui import Progress, bold, dim, green, red, yellow

# ------------------------------------------------------------------ seen list


def load_seen() -> dict:
    try:
        return json.loads(config.SEEN_PATH.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_seen(seen: dict) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    # keep the file small: forget anything older than 30 days
    cutoff = time.time() - 30 * 86400
    seen = {k: v for k, v in seen.items() if v.get("ts", 0) > cutoff}
    tmp = config.SEEN_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(seen))
    tmp.replace(config.SEEN_PATH)


def is_new(deal: scoring.Deal, seen: dict) -> bool:
    old = seen.get(deal.item_id)
    return old is None or deal.total <= old.get("total", 0) * 0.9   # re-alert on a 10% drop


# ----------------------------------------------------------------------- scan


def make_client(cfg: dict, demo: bool):
    if demo:
        return ebay.DemoClient()
    if not config.has_ebay_keys(cfg):
        raise SystemExit(red("No eBay keys yet. Run Setup (menu option 3), or try --demo.\n")
                         + "Keys are free at https://developer.ebay.com (Application Keys, Production).")
    return ebay.EbayClient(cfg["ebay_app_id"], cfg["ebay_cert_id"])


def scan_once(cfg: dict, client, alerts: bool = True, show_all: bool = False) -> list:
    """One pass over every enabled search. Returns the list of NEW deals."""
    searches = [s for s in cfg["searches"] if s.get("enabled", True)]
    if not searches:
        print(yellow("No searches are enabled. Edit the config file."))
        return []
    prog = Progress(len(searches) + 1, f"Scanning {len(searches)} searches")
    found, errors = {}, []
    for s in searches:
        prog.step(f"Searching: {s['name']}")
        try:
            items = client.search(s["query"], s["max"], cfg.get("country", "US"))
        except ebay.EbayError as e:
            if "keys" in str(e):
                prog.finish("Stopped")
                raise SystemExit(red(str(e)))
            errors.append(f"{s['name']}: {e}")
            prog.advance()
            continue
        for it in items:
            d = scoring.evaluate(it, s, cfg)
            if d and (d.item_id not in found or d.total < found[d.item_id].total):
                found[d.item_id] = d
        prog.advance()

    prog.step("Checking what's new")
    seen = load_seen() if alerts else {}
    deals = sorted(found.values(), key=lambda d: -d.score)
    new = [d for d in deals if is_new(d, seen)]
    prog.advance()
    prog.finish(f"{len(deals)} matches, {len(new)} new")

    for e in errors:
        print(yellow(f"  warning: {e}"))
    shown = deals if show_all else new
    if not shown:
        print(dim("Nothing new right now."))
    for d in shown:
        tag = green("NEW ") if d in new else dim("seen ")
        print("\n" + tag + notify.format_deal(d))

    if alerts and new:
        from .engine import pick_alerts
        picks = pick_alerts(cfg, new)
        prog2 = Progress(max(len(picks), 1), f"\nSending {len(picks)} alert(s)")
        for d in picks:
            prog2.step(f"Alerting: {d.title[:40]}")
            for err in notify.send_alert(cfg, d):
                prog2.note(yellow(f"  alert problem: {err}"))
            prog2.advance()
        if len(new) > len(picks) and picks:
            notify.send_text(cfg, f"{len(new) - len(picks)} more new listing(s)", "Run a scan to see the rest.")
        for d in new:
            seen[d.item_id] = {"total": d.total, "ts": time.time()}
        prog2.finish("Alerts sent")
        save_seen(seen)
    return new


def countdown(seconds: int) -> None:
    try:
        for left in range(seconds, 0, -1):
            if sys.stdout.isatty():
                sys.stdout.write(f"\r\033[KNext scan in {left // 60}:{left % 60:02d}  (Ctrl+C to stop)")
                sys.stdout.flush()
            time.sleep(1)
    finally:
        if sys.stdout.isatty():
            sys.stdout.write("\r\033[K")


def watch(cfg: dict, client, alerts: bool = True) -> None:
    mins = max(5, float(cfg.get("interval_minutes", 10)))
    print(bold(f"Watching every {mins:g} minutes. Ctrl+C to stop."))
    try:
        while True:
            print(dim(time.strftime("\n--- %Y-%m-%d %H:%M:%S ---")))
            try:
                scan_once(cfg, client, alerts)
            except ebay.EbayError as e:
                print(yellow(f"Scan failed, will retry: {e}"))
            if sys.stdout.isatty():
                countdown(int(mins * 60))
            else:
                time.sleep(int(mins * 60))
    except KeyboardInterrupt:
        print("\nStopped.")


# ---------------------------------------------------------------------- setup


def ask(prompt: str, default: str = "", secret: bool = False) -> str:
    shown = f" [{'*' * 6 if secret and default else default}]" if default else ""
    fn = getpass.getpass if secret else input
    val = fn(f"{prompt}{shown}: ").strip()
    return val or default


def setup(cfg: dict) -> dict:
    steps = Progress(4, "Setup")
    steps.step("eBay keys")
    print("\n\nFree keys: https://developer.ebay.com -> sign in -> Application Keys -> Production.")
    cfg["ebay_app_id"] = ask("App ID (Client ID)", cfg.get("ebay_app_id", ""))
    cfg["ebay_cert_id"] = ask("Cert ID (Client Secret)", cfg.get("ebay_cert_id", ""), secret=True)
    steps.advance("Testing eBay keys")
    if config.has_ebay_keys(cfg):
        try:
            ebay.EbayClient(cfg["ebay_app_id"], cfg["ebay_cert_id"]).token()
            steps.note(green("  eBay keys work."))
        except Exception as e:
            steps.note(red(f"  eBay test failed: {e}"))
    steps.advance("Telegram alerts (optional)")
    print("\n\nTelegram: message @BotFather, send /newbot, paste the token. Leave blank to skip.")
    cfg["telegram_token"] = ask("Bot token", cfg.get("telegram_token", ""), secret=True)
    if cfg["telegram_token"]:
        try:
            print("  Bot:", "@" + notify.telegram_check(cfg["telegram_token"]))
            input("  Open your bot in Telegram, press Start / send it a message, then press Enter... ")
            chats = notify.telegram_find_chats(cfg["telegram_token"])
            if chats:
                cfg["telegram_chat_id"] = str(chats[0][0])
                print(green(f"  Found chat: {chats[0][1]} ({chats[0][0]})"))
            else:
                print(yellow("  No messages found. Run Setup again after messaging the bot."))
        except RuntimeError as e:
            print(red(f"  {e}"))
    steps.advance("Saving")
    config.save(cfg)
    steps.finish(f"Saved to {config.CONFIG_PATH}")
    return cfg


def test_alert(cfg: dict) -> None:
    d = scoring.Deal("test", "Test", "Test alert: Tesla P40 24GB (not a real listing)", 250, 0, 250,
                     "https://www.ebay.com", "demo", 99.9, 1000, "US", "Used", ["FIXED_PRICE"],
                     "", "GREAT", 90, ["this is only a test"])
    prog = Progress(2, "Test alert")
    prog.step("Sending")
    errs = notify.send_alert(cfg, d)
    prog.advance()
    prog.finish("Done")
    for e in errs:
        print(red(e))
    if not errs:
        print(green("Sent. Check Telegram / desktop notifications."))


# --------------------------------------------------------------------- update


def run_update(cfg: dict, restart: bool = False) -> bool:
    prog = Progress(7, f"Updating from github.com/{cfg.get('update_repo')}")

    def step(msg):
        prog.advance()
        prog.step(msg)
    before = get_version()
    try:
        new = updater.update(cfg, step)
    except updater.UpdateError as e:
        prog.note(red(f"\nUpdate failed: {e}"))
        return False
    if updater.parse_version(new) > updater.parse_version(before):
        prog.finish(f"Updated to {new}")
        if restart:
            print("Restarting...")
            os.execv(sys.executable, [sys.executable, "-m", "dealhunter"] + sys.argv[1:])
        print("Restart the app to use the new version.")
        return True
    prog.finish(f"Already on the latest version ({new})")
    return False


def update_notice(cfg: dict) -> str:
    if not cfg.get("check_updates_on_start", True):
        return ""
    try:
        cur, latest, newer = updater.check(cfg)
    except updater.UpdateError:
        return ""
    return yellow(f"Update available: {cur} -> {latest}  (menu option 5)") if newer else ""


# ----------------------------------------------------------------------- menu


def show_searches(cfg: dict) -> None:
    for s in cfg["searches"]:
        on = green("on ") if s.get("enabled", True) else dim("off")
        print(f"  {on} {s['name']:<22} great <= ${s['great']}, max ${s['max']}")
    print(dim(f"\nEdit searches in {config.CONFIG_PATH}"))


def menu(cfg: dict, demo: bool) -> None:
    notice = update_notice(cfg)
    while True:
        print(bold(f"\nLLM Deal Hunter {get_version()}") + (dim("  (demo mode)") if demo else ""))
        if notice:
            print(notice)
        print("  1  Scan now\n  2  Watch (keep scanning)\n  3  Setup (eBay + Telegram)\n"
              "  4  Send a test alert\n  5  Update from GitHub\n  6  Show searches\n  0  Quit")
        try:
            choice = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        try:
            if choice == "1":
                scan_once(cfg, make_client(cfg, demo), alerts=not demo, show_all=demo)
            elif choice == "2":
                watch(cfg, make_client(cfg, demo), alerts=not demo)
            elif choice == "3":
                cfg = setup(cfg)
            elif choice == "4":
                test_alert(cfg)
            elif choice == "5":
                if run_update(cfg, restart=True):
                    return
                notice = ""
            elif choice == "6":
                show_searches(cfg)
            elif choice in ("0", "q"):
                return
        except ebay.EbayError as e:
            print(red(str(e)))
        except KeyboardInterrupt:
            print("\nStopped.")


# ----------------------------------------------------------------------- main


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="dealhunter", description="Watch eBay for LLM-build parts.")
    ap.add_argument("command", nargs="?", default="auto",
                    choices=["auto", "gui", "menu", "scan", "watch", "setup", "update", "test-alert", "version",
                             "install-shortcut"],
                    help="auto opens the window if Qt and a display are available, else the terminal menu")
    ap.add_argument("--demo", action="store_true", help="use built-in sample listings, no keys, no alerts")
    ap.add_argument("--no-alerts", action="store_true", help="print results only; don't alert or remember")
    ap.add_argument("--all", action="store_true", help="show every match, not only new ones")
    ap.add_argument("--config", help="path to a config file")
    args = ap.parse_args(argv)

    cfg = config.load(args.config) if args.config else config.load()
    alerts = not (args.demo or args.no_alerts)

    if args.command == "version":
        print(get_version())
    elif args.command == "install-shortcut":
        install_shortcut()
    elif args.command == "setup":
        setup(cfg)
    elif args.command == "update":
        run_update(cfg)
    elif args.command == "test-alert":
        test_alert(cfg)
    elif args.command == "scan":
        try:
            scan_once(cfg, make_client(cfg, args.demo), alerts, args.all or args.demo)
        except ebay.EbayError as e:
            print(red(str(e)))
            return 1
    elif args.command == "watch":
        notice = update_notice(cfg)
        if notice:
            print(notice)
        watch(cfg, make_client(cfg, args.demo), alerts)
    elif args.command in ("auto", "gui") and _gui_possible(args.command == "gui"):
        from . import gui
        return gui.main(cfg, args.demo)
    elif not sys.stdin.isatty():
        scan_once(cfg, make_client(cfg, args.demo), alerts, args.all or args.demo)
    else:
        menu(cfg, args.demo)
    return 0


def install_shortcut() -> None:
    """Add LLM Deal Hunter to the desktop's application menu (KDE, GNOME and others read this)."""
    import shutil
    import subprocess
    from pathlib import Path
    from . import ROOT
    prog = Progress(3, "Installing shortcut")
    prog.step("Writing the launcher entry")
    apps = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "applications"
    apps.mkdir(parents=True, exist_ok=True)
    target = apps / "llm-deal-hunter.desktop"
    root = Path(ROOT).resolve()
    target.write_text(
        "[Desktop Entry]\nType=Application\nName=LLM Deal Hunter\n"
        "Comment=Watch eBay for Tesla P40s and used workstations\n"
        f"Exec={root / 'dealhunter.sh'} gui\nPath={root}\nIcon={root / 'assets' / 'icon.svg'}\n"
        "Terminal=false\nCategories=Utility;\nStartupWMClass=llm-deal-hunter\n")
    target.chmod(0o755)
    prog.advance("Refreshing the application menu")
    for cmd in (["update-desktop-database", str(apps)], ["kbuildsycoca6", "--noincremental"]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    prog.advance("Done")
    prog.finish(f"Installed {target}")
    print("Open your application menu and search for LLM Deal Hunter.\n"
          "To pin it: right-click it there and choose Pin to Task Manager.")


def _gui_possible(required: bool) -> bool:
    """True if the window can open. If the person asked for it explicitly, say what is missing."""
    try:
        import PyQt6.QtWidgets  # noqa: F401
    except ImportError:
        if required:
            raise SystemExit("The window needs PyQt6. On CachyOS run:  sudo pacman -S python-pyqt6")
        return False
    has_display = bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")
                       or os.environ.get("QT_QPA_PLATFORM"))
    if required and not has_display:
        raise SystemExit("No display found (WAYLAND_DISPLAY / DISPLAY is empty).")
    return has_display
