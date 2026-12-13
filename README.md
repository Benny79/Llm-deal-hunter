# LLM Deal Hunter

Watches eBay for the parts of a budget multi-GPU LLM box (Tesla P40 cards and used HP Z440/Z640 /
Dell T7810/T7820 workstations), filters out junk using a shopping checklist, and alerts you on
Telegram and your desktop when something good appears. It finds and alerts; **you** place the bid.

Runs on CachyOS / any Linux with Python 3.10+. No pip packages needed.

## Install

```bash
cd ~/Projects
git clone https://github.com/Benny79/llm-deal-hunter.git
cd ~/Projects/llm-deal-hunter
./dealhunter.sh --demo        # try it with sample listings first, no keys needed
```

## First run

```bash
cd ~/Projects/llm-deal-hunter
./dealhunter.sh               # opens the menu
```

Pick **3 Setup**. You need:

1. **eBay keys** (free): <https://developer.ebay.com> > sign in > Application Keys > *Production*.
   Copy the **App ID (Client ID)** and **Cert ID (Client Secret)**.
2. **Telegram** (optional): message `@BotFather`, send `/newbot`, paste the token, then message your bot once.

Your keys are saved to `~/.config/llm-deal-hunter/config.json` (readable only by you), outside the
app folder, so updates never touch them.

## Commands

| Command | What it does |
|---|---|
| `./dealhunter.sh` | Menu |
| `./dealhunter.sh scan` | One scan |
| `./dealhunter.sh watch` | Scan every `interval_minutes` (default 10) |
| `./dealhunter.sh setup` | Keys + Telegram wizard |
| `./dealhunter.sh update` | **Update from GitHub** |
| `./dealhunter.sh test-alert` | Send a fake alert |
| `--demo`, `--no-alerts`, `--all` | Sample data / print only / show already-seen matches too |

Every command shows a step-by-step progress bar while it runs.

## Updating

Menu option 5, or `./dealhunter.sh update`. It checks `VERSION` on GitHub and:

- if the folder is a **git clone**: runs a fast-forward `git pull` (it stops if you have local edits);
- otherwise: downloads the branch zip, **backs up** the current files to
  `~/.local/share/llm-deal-hunter/backup/`, and swaps in the new ones.

The menu also tells you when an update is available. Turn that off with `"check_updates_on_start": false`.
For a private repo, put a GitHub token with read access in `github_token` in the config.

## What counts as a deal

Edit `~/.config/llm-deal-hunter/config.json`. Each search has a `great` price (rated GREAT), a `max`
price (rated FAIR up to here), `must_match` regexes, `reject_words`, and for workstations `min_ram_gb`.
Seller feedback must be at least `min_feedback_pct` (98), items must ship from `country` (US), and
anything titled "for parts", "not working", etc. is skipped. Alerts also carry reminders such as
"24GB not stated" or "check PSU wattage and 8-pin plugs".

Items are remembered in `~/.local/share/llm-deal-hunter/seen.json`, so you're alerted once per
listing, again only if the price drops 10% or more.

## Run in the background

See `systemd/dealhunter.service`.

## Tests

```bash
cd ~/Projects/llm-deal-hunter
python3 -m unittest discover -s tests -t .
```

Notes: uses eBay's official Browse API (5,000 calls/day on a default key; the default 6 searches
every 10 minutes is about 860/day). Always check photos and seller details before buying.


## Windowed mode (1.1)

`./dealhunter.sh` now opens a window when PyQt6 and a display are available (otherwise the terminal menu).
The window uses plain Qt widgets with no stylesheet, so it follows your desktop theme: on KDE Plasma it takes
your color scheme, icons and fonts, light or dark.

    sudo pacman -S python-pyqt6          # CachyOS, once
    cd ~/llm-deal-hunter && ./dealhunter.sh gui          # force the window
    cd ~/llm-deal-hunter && ./dealhunter.sh menu         # force the terminal menu
    cd ~/llm-deal-hunter && ./dealhunter.sh gui --demo   # sample listings, no keys

Tabs: Deals (double-click a row to open the listing, F5 to scan, Watch to keep scanning), Searches
(turn searches on or off, set price limits), Settings (eBay keys, Telegram, interval, update repo).
The Update button pulls from GitHub and offers to restart.


## Parts searches (1.9)

Besides the P40 and the workstations, the app watches three small parts you need for a P40 build:

- **P40 EPS power adapter**: dual PCIe 6-pin (from the PSU) to EPS 8-pin (into the card). Direction matters.
- **P40 blower fan kit**: the P40 is passive and needs forced air.
- **Cheap display card**: any old Radeon (HD 5450 and similar) to see the installer, because the Xeon has no onboard video and the P40 has no video out. Pull it afterwards and run headless over SSH.

Workstation listings now carry a note to ask the seller for PSU wattage (700W+ with two 6-pin PCIe cables for one P40) and to enable Above 4G decoding in BIOS. Rankings use raw specs only; returns and warranties are not scored.
Existing installs get the new searches added once on the next start. A search you delete stays deleted.

## Other GPUs (1.9.1)

The app also watches the **Tesla M40 24GB** (cheaper, slower, same memory) and the **Tesla P100 16GB** (faster, but only 16GB). Listings are checked for the right memory size, and the Specs column scores a 16GB card lower than a 24GB one. They are added to existing installs once; turn them off in the Searches tab if you don't want them.


## LLM Model Downloader (`modeldl`)

A windowed app that downloads Ollama models straight from the Ollama registry to a disk of your
choice. Nothing is installed: it needs only Python and PyQt6 (which Deal Hunter already uses).
Files are saved in Ollama's own layout (`blobs/` and `manifests/`), so the folder can be copied
to the LLM box as-is.

```
cd ~/llm-deal-hunter && ./modeldl.sh
```

* **Models tab:** every model with its size, status, a progress bar and its own Download button
  (Resume if it was stopped). *Download all* queues the rest. *Add model* adds any Ollama name.
* **Settings tab:** the download folder (auto-finds the disk labeled F), a speed limit in MB/s
  that applies instantly even mid-download, and the checksum check.
* **Check updates:** fetches from this repo and fast-forwards (it also updates Deal Hunter,
  since they share the repo). Your settings live in `~/.config/llm-model-downloader`.
* The model list is `modeldl/models.json`. Run `cd ~/llm-deal-hunter && ./modeldl.sh install-shortcut`
  to add a launcher to the application menu.
