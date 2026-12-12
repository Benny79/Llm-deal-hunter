"""Self-update from GitHub.

* If the app folder is a git clone: `git pull --ff-only` (refuses if you have local edits).
* Otherwise: downloads the branch zip, backs up the current files, swaps them in.
Your config and seen-list live in ~/.config and ~/.local/share, so they are never touched.
"""
import io
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import ROOT, get_version
from .config import DATA_DIR

MANAGED = ["dealhunter", "tests", "systemd", "assets", "VERSION", "README.md", "dealhunter.sh", ".gitignore"]


class UpdateError(RuntimeError):
    pass


def parse_version(v: str) -> tuple:
    nums = [int(x) for x in re.findall(r"\d+", v or "")[:3]]
    return tuple(nums + [0] * (3 - len(nums)))


def _urls(cfg: dict) -> tuple:
    repo, branch = cfg.get("update_repo", ""), cfg.get("update_branch", "main")
    token = cfg.get("github_token", "")
    if cfg.get("update_version_url") and cfg.get("update_zip_url"):   # used by the tests
        return cfg["update_version_url"], cfg["update_zip_url"], {}
    if token:
        hdr = {"Authorization": f"Bearer {token}", "User-Agent": "llm-deal-hunter"}
        return (f"https://api.github.com/repos/{repo}/contents/VERSION?ref={branch}",
                f"https://api.github.com/repos/{repo}/zipball/{branch}",
                {**hdr, "Accept": "application/vnd.github.raw+json"})
    return (f"https://raw.githubusercontent.com/{repo}/{branch}/VERSION",
            f"https://github.com/{repo}/archive/refs/heads/{branch}.zip",
            {"User-Agent": "llm-deal-hunter"})


def _get(url: str, headers: dict, timeout: int = 30) -> bytes:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError("Couldn't find the repo or branch on GitHub (404). If it's private, "
                              "set github_token in the config; otherwise check update_repo.")
        raise UpdateError(f"GitHub returned {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise UpdateError(f"Couldn't reach GitHub: {e}")


def latest_version(cfg: dict) -> str:
    vurl, _, hdr = _urls(cfg)
    return _get(vurl, hdr, timeout=8).decode().strip()


def check(cfg: dict) -> tuple:
    """(current, latest, update_available). Raises UpdateError if GitHub can't be reached."""
    cur, latest = get_version(), latest_version(cfg)
    return cur, latest, parse_version(latest) > parse_version(cur)


def _is_git_clone() -> bool:
    if not (ROOT / ".git").exists() or not shutil.which("git"):
        return False
    r = subprocess.run(["git", "-C", str(ROOT), "remote"], capture_output=True, text=True)
    return "origin" in r.stdout.split()


def _git(*args) -> str:
    r = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise UpdateError(f"git {' '.join(args)} failed: {(r.stderr or r.stdout).strip()}")
    return r.stdout.strip()


def _update_git(cfg: dict, step) -> None:
    branch = cfg.get("update_branch", "main")
    step("Checking for local edits")
    if _git("status", "--porcelain", "--untracked-files=no"):
        raise UpdateError("You have local changes in the app folder. Commit or stash them "
                          "(git stash), then update again.")
    step("Fetching from GitHub")
    _git("fetch", "origin", branch)
    step("Applying update (fast-forward only)")
    _git("merge", "--ff-only", "FETCH_HEAD")


def _update_zip(cfg: dict, step) -> None:
    _, zurl, hdr = _urls(cfg)
    step("Downloading update")
    data = _get(zurl, hdr, timeout=60)
    step("Checking download")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        bad = zf.testzip()
    except zipfile.BadZipFile:
        raise UpdateError("The download wasn't a valid zip. Nothing was changed.")
    if bad:
        raise UpdateError(f"Corrupt file in download ({bad}). Nothing was changed.")
    names = zf.namelist()
    top = names[0].split("/")[0] + "/"
    if not any(n == top + "VERSION" for n in names) or not any(n.startswith(top + "dealhunter/") for n in names):
        raise UpdateError("The download doesn't look like this app. Nothing was changed.")

    step("Backing up current version")
    backup = DATA_DIR / "backup" / f"{get_version()}-{time.strftime('%Y%m%d-%H%M%S')}"
    backup.mkdir(parents=True, exist_ok=True)
    for name in MANAGED:
        src = ROOT / name
        if src.is_dir():
            shutil.copytree(src, backup / name, ignore=shutil.ignore_patterns("__pycache__"))
        elif src.exists():
            shutil.copy2(src, backup / name)

    step("Installing new files")
    with tempfile.TemporaryDirectory() as tmp:
        zf.extractall(tmp)
        new_root = Path(tmp) / top.rstrip("/")
        for name in MANAGED:
            src, dst = new_root / name, ROOT / name
            if not src.exists():
                continue
            if dst.is_dir():
                shutil.rmtree(dst)
            if src.is_dir():
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
    launcher = ROOT / "dealhunter.sh"
    if launcher.exists():
        launcher.chmod(0o755)


def update(cfg: dict, step=lambda msg: None) -> str:
    """Runs the update. `step(msg)` is called as each stage begins. Returns the new version."""
    step("Checking latest version")
    cur, latest, newer = check(cfg)
    if not newer:
        return cur
    if _is_git_clone():
        _update_git(cfg, step)
    else:
        _update_zip(cfg, step)
    step("Verifying")
    new = (ROOT / "VERSION").read_text().strip()
    if parse_version(new) <= parse_version(cur):
        raise UpdateError(f"Update ran but the version is still {new}.")
    return new
