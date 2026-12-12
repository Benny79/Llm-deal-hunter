"""Windowed front end. Uses plain Qt widgets with no stylesheet, so it takes on the
desktop's own theme (KDE Plasma color scheme, icons, fonts, light or dark) automatically."""
import os
import sys
import threading
import time

from PyQt6.QtCore import QByteArray, QSettings, QSize, QThread, QTimer, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QFontDatabase, QAction, QColor, QDesktopServices, QFont, QGuiApplication, QIcon, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QPlainTextEdit, QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QSpinBox, QTableWidget,
    QTableWidgetItem, QTabWidget, QToolBar, QVBoxLayout, QWidget,
)

from . import config, ebay, engine, notify, scoring, updater, get_version


def themed_icon(name: str) -> QIcon:
    """Icon from the desktop's icon theme (Breeze on Plasma)."""
    return QIcon.fromTheme(name)


class Worker(QThread):
    progress = pyqtSignal(int, int, str)
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(lambda i, n, m: self.progress.emit(i, n, m)))
        except SystemExit as e:
            self.failed.emit(str(e))
        except Exception as e:  # shown to the person, never swallowed
            self.failed.emit(str(e))


def placeholder(kind: str) -> QImage:
    """Stand-in picture for demo mode (real listings use the eBay photo)."""
    img = QImage(THUMB_W * 2, THUMB_H * 2, QImage.Format.Format_ARGB32)
    pal = QGuiApplication.palette()
    img.fill(pal.alternateBase().color())
    p = QPainter(img)
    p.setPen(pal.mid().color())
    f = QFont(p.font())
    f.setPointSize(26)
    p.setFont(f)
    p.drawRect(2, 2, img.width() - 4, img.height() - 4)
    p.setPen(pal.text().color())
    p.drawText(img.rect(), Qt.AlignmentFlag.AlignCenter, {"gpu": "GPU", "part": "PART"}.get(kind, "PC"))
    p.end()
    return img


class ThumbLoader(QThread):
    """Fetches listing photos one by one (cached on disk) so the table never waits on the network."""
    got = pyqtSignal(str, QImage)

    def __init__(self, urls, parent=None):
        super().__init__(parent)
        self.urls = urls

    def run(self):
        import hashlib
        import urllib.request
        cache = config.DATA_DIR / "thumbs"
        for url in self.urls:
            if url.startswith("demo:"):
                self.got.emit(url, placeholder(url[5:]))
                continue
            path = cache / (hashlib.sha1(url.encode()).hexdigest() + ".img")
            try:
                if not path.exists():
                    cache.mkdir(parents=True, exist_ok=True)
                    req = urllib.request.Request(url, headers={"User-Agent": "llm-deal-hunter"})
                    with urllib.request.urlopen(req, timeout=15) as r:
                        path.write_bytes(r.read(3_000_000))
                img = QImage(str(path))
                if not img.isNull():
                    self.got.emit(url, img)
            except Exception:
                continue   # a missing photo is not worth an error dialog


EBAY_HELP = """
<h3>Getting your eBay App ID and Cert ID</h3>
<p>These come from eBay's developer site. You need a free eBay Developers Program account,
which is separate from your normal eBay login.</p>
<ol>
<li>Go to <a href="https://developer.ebay.com">developer.ebay.com</a> and sign in with your eBay account.
Register for the developer program if it asks.</li>
<li>Open <b>Your Account</b>, then <b>Application Keys</b>.</li>
<li>Click <b>Create a keyset</b> and confirm your contact information. Pick <b>Production</b>.
Sandbox keys only see fake test listings.</li>
<li>Copy the <b>App ID</b> (also called Client ID) into the App ID box here.</li>
<li>Copy the <b>Cert ID</b> (also called Client Secret) into the Cert ID box here.
The Dev ID isn't used.</li>
<li>Press <b>Test eBay keys</b>, then <b>Save settings</b>.</li>
</ol>
<p>If eBay shows <i>"Your Keyset is currently disabled"</i>, click the link in that message and finish
eBay's compliance form. Production keys don't work until you do.</p>
<p>Treat the Cert ID like a password. You can reset it from the same eBay page if it ever leaks.</p>
"""

TELEGRAM_HELP = """
<h3>Setting up Telegram alerts (optional)</h3>
<p>Telegram sends deal alerts to your phone. Without it you only get desktop notifications.</p>
<ol>
<li>In Telegram, search for <b>@BotFather</b> and open it.</li>
<li>Send <code>/newbot</code> and follow the prompts to name your bot.</li>
<li>BotFather replies with a <b>token</b>. Paste it into the Bot token box here.</li>
<li>Open your new bot in Telegram and press <b>Start</b>, or send it any message.
The bot can't message you until you do this.</li>
<li>Back here, press <b>Find my chat ID</b>. It fills in the Chat ID box.</li>
<li>Press <b>Save settings</b>, then the <b>Test alert</b> button in the toolbar to confirm your phone buzzes.</li>
</ol>
<p>Keep the token private. Anyone with it can control your bot.</p>
"""


def show_help(parent, title: str, html: str):
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.resize(520, 440)
    label = QLabel(html)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setOpenExternalLinks(True)
    label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dlg.reject)
    lay = QVBoxLayout(dlg)
    lay.addWidget(label, 1)
    lay.addWidget(buttons)
    dlg.exec()


class NumItem(QTableWidgetItem):
    """Sorts by number but shows text such as $279."""
    def __init__(self, value: float, text: str):
        super().__init__(text)
        self.value = value
        self.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def __lt__(self, other):
        return self.value < getattr(other, "value", 0)


DEAL_COLS = ["Photo", "New", "Rating", "Value", "Specs", "Total", "Title", "Search", "Seller", "Notes"]
C_PHOTO, C_NEW, C_RATING, C_VALUE, C_SPEC, C_TOTAL, C_TITLE = 0, 1, 2, 3, 4, 5, 6
THUMB_W, THUMB_H = 96, 72
DEFAULT_WIDTHS = [THUMB_W + 12, 50, 70, 60, 60, 80, 290, 120, 130]


class MainWindow(QMainWindow):
    logged = pyqtSignal(str)

    def __init__(self, cfg: dict, demo: bool):
        super().__init__()
        self.cancel_event = threading.Event()
        self.task_started = 0.0
        self._stoppable = False
        self.cfg, self.demo = cfg, demo
        self.deals: list = []
        self.new_ids: set = set()
        self.worker: Worker | None = None
        self.next_scan = 0.0
        self.setWindowTitle(f"LLM Deal Hunter {get_version()}" + ("  (demo mode)" if demo else ""))
        self.resize(1100, 640)

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)
        self.tabs.addTab(self._deals_tab(), themed_icon("view-list-details"), "Deals")
        self.tabs.addTab(self._searches_tab(), themed_icon("edit-find"), "Searches")
        self.tabs.addTab(self._settings_tab(), themed_icon("configure"), "Settings")
        self.tabs.addTab(self._log_tab(), themed_icon("text-x-generic"), "Log")
        self.logged.connect(self._append_log)
        self._toolbar()
        self._statusbar()

        self.clock = QTimer(self)
        self.clock.timeout.connect(self._tick)
        self.clock.start(1000)
        QTimer.singleShot(300, self._check_update_on_start)

    # ------------------------------------------------------------------ layout
    def _toolbar(self):
        tb = QToolBar("Main")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(tb)
        self.act_scan = QAction(themed_icon("view-refresh"), "Scan now", self)
        self.act_scan.setShortcut("F5")
        self.act_scan.triggered.connect(self.scan_now)
        self.act_watch = QAction(themed_icon("media-playback-start"), "Watch", self)
        self.act_watch.setCheckable(True)
        self.act_watch.setToolTip("Keep scanning on the interval set in Settings")
        self.act_watch.toggled.connect(self._watch_toggled)
        self.act_stop = QAction(themed_icon("process-stop"), "Stop", self)
        self.act_stop.setShortcut("Esc")
        self.act_stop.setToolTip("Stop the scan after the current request finishes (Esc)")
        self.act_stop.setEnabled(False)
        self.act_stop.triggered.connect(self.stop_scan)
        self.act_test = QAction(themed_icon("notifications"), "Test alert", self)
        self.act_test.triggered.connect(self.test_alert)
        self.act_update = QAction(themed_icon("system-software-update"), "Update", self)
        self.act_update.triggered.connect(self.run_update)
        for a in (self.act_scan, self.act_stop, self.act_watch, self.act_test, self.act_update):
            tb.addAction(a)

    def _statusbar(self):
        sb = self.statusBar()
        self.status = QLabel("Ready")
        self.bar = QProgressBar()
        self.bar.setMaximumWidth(260)
        self.bar.setTextVisible(True)
        self.bar.hide()
        self.countdown = QLabel("")
        self.elapsed = QLabel("")
        self.update_label = QLabel("")
        sb.addWidget(self.status, 1)
        sb.addPermanentWidget(self.countdown)
        sb.addPermanentWidget(self.elapsed)
        sb.addPermanentWidget(self.bar)
        sb.addPermanentWidget(self.update_label)

    def _deals_tab(self) -> QWidget:
        self.table = QTableWidget(0, len(DEAL_COLS))
        self.table.setHorizontalHeaderLabels(DEAL_COLS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().hide()
        self.table.setWordWrap(False)
        self.table.setIconSize(QSize(THUMB_W, THUMB_H))
        self.table.verticalHeader().setDefaultSectionSize(THUMB_H + 8)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        h.setStretchLastSection(True)
        h.setSectionsMovable(True)
        h.setToolTip("Drag a column header to reorder it. Right-click for a column list. Your layout is remembered.")
        h.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        h.customContextMenuRequested.connect(self._header_menu)
        for i, w in enumerate(DEFAULT_WIDTHS):
            self.table.setColumnWidth(i, w)
        self._restore_columns()
        h.sectionMoved.connect(lambda *a: self._save_columns())
        h.sectionResized.connect(lambda *a: self._save_columns())
        self.table.cellDoubleClicked.connect(lambda r, c: self.open_row(r))
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._row_menu)

        self.empty = QLabel("No scan yet. Press Scan now (F5).")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setEnabled(False)

        self.btn_open = QPushButton(themed_icon("internet-web-browser"), "Open listing")
        self.btn_open.clicked.connect(lambda: self.open_row(self.table.currentRow()))
        self.summary = QLabel("")
        row = QHBoxLayout()
        row.addWidget(self.summary, 1)
        row.addWidget(self.btn_open)

        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(self.empty)
        lay.addWidget(self.table, 1)
        lay.addLayout(row)
        self.table.hide()
        return w

    def _searches_tab(self) -> QWidget:
        self.stable = QTableWidget(0, 4)
        self.stable.setHorizontalHeaderLabels(["On", "Search", "Great at or under ($)", "Never above ($)"])
        self.stable.verticalHeader().hide()
        self.stable.setAlternatingRowColors(True)
        self.stable.horizontalHeader().setStretchLastSection(True)
        self.stable.setColumnWidth(0, 50)
        self.stable.setColumnWidth(1, 260)
        self.stable.setColumnWidth(2, 170)
        self._fill_searches()
        save = QPushButton(themed_icon("document-save"), "Save searches")
        save.clicked.connect(self.save_searches)
        hint = QLabel("Prices are the total with shipping. Anything above the top limit is ignored.")
        hint.setEnabled(False)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(self.stable, 1)
        row = QHBoxLayout()
        row.addWidget(hint, 1)
        row.addWidget(save)
        lay.addLayout(row)
        return w

    def _fill_searches(self):
        self.stable.setRowCount(0)
        for s in self.cfg["searches"]:
            r = self.stable.rowCount()
            self.stable.insertRow(r)
            on = QTableWidgetItem()
            on.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            on.setCheckState(Qt.CheckState.Checked if s.get("enabled", True) else Qt.CheckState.Unchecked)
            name = QTableWidgetItem(s["name"])
            name.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.stable.setItem(r, 0, on)
            self.stable.setItem(r, 1, name)
            self.stable.setItem(r, 2, QTableWidgetItem(str(s["great"])))
            self.stable.setItem(r, 3, QTableWidgetItem(str(s["max"])))

    def _log_tab(self) -> QWidget:
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(3000)
        self.log_view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.log_view.setPlaceholderText("Scan details appear here: what is being asked, what came back, what was dropped and why.")
        clear = QPushButton(themed_icon("edit-clear"), "Clear")
        clear.clicked.connect(self.log_view.clear)
        copy = QPushButton(themed_icon("edit-copy"), "Copy all")
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.log_view.toPlainText()))
        bar = QHBoxLayout()
        bar.addStretch(1)
        bar.addWidget(copy)
        bar.addWidget(clear)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(self.log_view, 1)
        lay.addLayout(bar)
        return w

    def _append_log(self, msg: str):
        self.log_view.appendPlainText(f"{time.strftime('%H:%M:%S')}  {msg}")

    def _settings_tab(self) -> QWidget:
        c = self.cfg
        self.f_app = QLineEdit(c.get("ebay_app_id", ""))
        self.f_cert = QLineEdit(c.get("ebay_cert_id", ""))
        self.f_cert.setEchoMode(QLineEdit.EchoMode.Password)
        self.f_tok = QLineEdit(c.get("telegram_token", ""))
        self.f_tok.setEchoMode(QLineEdit.EchoMode.Password)
        self.f_chat = QLineEdit(c.get("telegram_chat_id", ""))
        self.f_int = QSpinBox()
        self.f_int.setRange(5, 240)
        self.f_int.setSuffix(" min")
        self.f_int.setValue(int(c.get("interval_minutes", 10)))
        self.f_desk = QCheckBox("Show a desktop notification for new deals")
        self.f_desk.setChecked(c.get("desktop_notify", True))
        self.f_upd = QCheckBox("Check GitHub for updates when the app starts")
        self.f_upd.setChecked(c.get("check_updates_on_start", True))
        self.f_repo = QLineEdit(c.get("update_repo", ""))

        form = QFormLayout()
        form.addRow("eBay App ID", self.f_app)
        form.addRow("eBay Cert ID", self.f_cert)
        b1 = QPushButton("Test eBay keys")
        b1.clicked.connect(self.test_ebay)
        h1 = QPushButton(themed_icon("help-contextual"), "How do I get these?")
        h1.clicked.connect(lambda: show_help(self, "eBay keys", EBAY_HELP))
        r1 = QHBoxLayout()
        r1.addWidget(b1)
        r1.addWidget(h1)
        r1.addStretch(1)
        form.addRow("", r1)
        form.addRow("Telegram bot token", self.f_tok)
        form.addRow("Telegram chat ID", self.f_chat)
        b2 = QPushButton("Find my chat ID")
        b2.setToolTip("Send your bot any message in Telegram first, then press this")
        b2.clicked.connect(self.find_chat)
        h2 = QPushButton(themed_icon("help-contextual"), "How do I set this up?")
        h2.clicked.connect(lambda: show_help(self, "Telegram alerts", TELEGRAM_HELP))
        r2 = QHBoxLayout()
        r2.addWidget(b2)
        r2.addWidget(h2)
        r2.addStretch(1)
        form.addRow("", r2)
        form.addRow("Scan every", self.f_int)
        form.addRow("", self.f_desk)
        form.addRow("", self.f_upd)
        form.addRow("Update from GitHub repo", self.f_repo)
        link = QLabel('Free eBay keys: <a href="https://developer.ebay.com">developer.ebay.com</a> '
                      '(Application Keys, Production)')
        link.setOpenExternalLinks(True)
        form.addRow("", link)
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.addLayout(form)
        outer.addStretch(1)
        save = QPushButton(themed_icon("document-save"), "Save settings")
        save.setDefault(True)
        f = save.font()
        f.setBold(True)
        save.setFont(f)
        save.setMinimumHeight(36)
        save.setToolTip("Writes your settings to " + str(config.CONFIG_PATH))
        save.clicked.connect(self.save_settings)
        revert = QPushButton(themed_icon("edit-undo"), "Discard changes")
        revert.clicked.connect(self.revert_settings)
        self.save_note = QLabel("")
        bar = QHBoxLayout()
        bar.addWidget(self.save_note, 1)
        bar.addWidget(revert)
        bar.addWidget(save)
        outer.addLayout(bar)
        for fld in (self.f_app, self.f_cert, self.f_tok, self.f_chat, self.f_repo):
            fld.textChanged.connect(self._refresh_dirty)
        self.f_int.valueChanged.connect(self._refresh_dirty)
        self.f_desk.toggled.connect(self._refresh_dirty)
        self.f_upd.toggled.connect(self._refresh_dirty)
        return w

    # ------------------------------------------------------------------ running things
    def _busy(self, on: bool):
        for a, tip in ((self.act_scan, "Scan eBay now (F5)"), (self.act_test, "Send a test alert"),
                       (self.act_update, "Update from GitHub")):
            a.setEnabled(not on)
            a.setToolTip("Greyed out while a task is running. It comes back when the progress bar finishes."
                         if on else tip)
        self.act_stop.setEnabled(on and self._stoppable)
        self.task_started = time.time() if on else 0.0
        if on:
            self.bar.setValue(0)
            self.bar.show()
        else:
            self.bar.hide()

    def run_task(self, fn, on_done, label: str, stoppable: bool = False):
        if self.worker and self.worker.isRunning():
            return
        self._stoppable = stoppable
        self.cancel_event.clear()
        self._busy(True)
        self.status.setText(label)
        w = Worker(fn, self)
        w.progress.connect(self._progress)
        w.done.connect(lambda r: (self._busy(False), on_done(r)))
        w.failed.connect(self._failed)
        w.finished.connect(lambda: setattr(self, "worker", None))
        w.finished.connect(w.deleteLater)
        self.worker = w
        w.start()

    def _progress(self, i, n, msg):
        self.bar.setMaximum(max(n, 1))
        self.bar.setValue(i)
        self.bar.setFormat(f"{i}/{n}")
        self.status.setText(msg)

    def _failed(self, msg: str):
        self._busy(False)
        self.logged.emit(f"FAILED: {msg}")
        self.status.setText("Failed")
        QMessageBox.warning(self, "Something went wrong", msg)

    def _client(self):
        if self.demo:
            return ebay.DemoClient()
        if not config.has_ebay_keys(self.cfg):
            self.tabs.setCurrentIndex(2)
            QMessageBox.information(self, "eBay keys needed",
                                    "Enter your eBay App ID and Cert ID in Settings first, or run with --demo.")
            return None
        return ebay.EbayClient(self.cfg["ebay_app_id"], self.cfg["ebay_cert_id"])

    # ---- scan
    def scan_now(self):
        self._autosave_if_dirty()
        client = self._client()
        if not client:
            self.act_watch.setChecked(False)
            return
        if self.worker and self.worker.isRunning():
            return
        self.empty.setText("Scanning... see the Log tab for details.")
        self.run_task(lambda p: engine.run_scan(self.cfg, client, alerts=not self.demo, progress=p,
                                                log=self.logged.emit, cancel=self.cancel_event.is_set),
                      self._scan_done, "Scanning", stoppable=True)

    def stop_scan(self):
        self.cancel_event.set()
        self.act_stop.setEnabled(False)
        self.act_watch.setChecked(False)
        self.status.setText("Stopping... finishing the current request")
        self.logged.emit("Stop requested. Waiting for the current request to finish.")

    def _scan_done(self, res):
        self.deals = res.deals
        self.new_ids = {d.item_id for d in res.new}
        self._fill_deals()
        stamp = time.strftime("%H:%M")
        word = "Scan stopped" if res.cancelled else "Last scan"
        self.status.setText(f"{word} {stamp}: {len(res.deals)} matches, {len(res.new)} new"
                            + (f", {len(res.errors)} warning(s)" if res.errors else ""))
        if res.errors:
            self.status.setToolTip("\n".join(res.errors))
            for e in res.errors:
                self.logged.emit(f"warning: {e}")
        if self.act_watch.isChecked():
            self.next_scan = time.time() + self.cfg.get("interval_minutes", 10) * 60

    def _settings(self) -> QSettings:
        return QSettings("llm-deal-hunter", "app")

    def _save_columns(self):
        st = self._settings()
        st.setValue("deal_cols", self.table.horizontalHeader().saveState())
        st.setValue("deal_cols_n", len(DEAL_COLS))

    def _restore_columns(self):
        st = self._settings()
        state = st.value("deal_cols")
        # skip a saved layout from a version with different columns
        if isinstance(state, (QByteArray, bytes)) and int(st.value("deal_cols_n", 0)) == len(DEAL_COLS):
            self.table.horizontalHeader().restoreState(state)

    def _header_menu(self, pos):
        """Right-click the header: tick or untick columns, or reset the layout."""
        h = self.table.horizontalHeader()
        m = QMenu(self)
        for c, name in enumerate(DEAL_COLS):
            a = m.addAction(name)
            a.setCheckable(True)
            a.setChecked(not h.isSectionHidden(c))
            a.toggled.connect(lambda on, c=c: (h.setSectionHidden(c, not on), self._save_columns()))
        m.addSeparator()
        m.addAction(themed_icon("edit-undo"), "Reset column layout", self._reset_columns)
        m.exec(h.mapToGlobal(pos))

    def _reset_columns(self):
        h = self.table.horizontalHeader()
        for c in range(len(DEAL_COLS)):
            h.moveSection(h.visualIndex(c), c)
            h.setSectionHidden(c, False)
        for i, w in enumerate(DEFAULT_WIDTHS):
            self.table.setColumnWidth(i, w)
        self._save_columns()

    def _fill_deals(self):
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        pal = QGuiApplication.palette()
        tint = pal.highlight().color()
        tint.setAlpha(55)
        for d in self.deals:
            r = self.table.rowCount()
            self.table.insertRow(r)
            cells = [
                QTableWidgetItem(),
                QTableWidgetItem("NEW" if d.item_id in self.new_ids else ""),
                NumItem(d.score, d.rating.title()),
                NumItem(d.value, str(d.value)),
                NumItem(d.spec, f"{d.spec}%"),
                NumItem(d.total, f"${d.total:,.0f}"),
                QTableWidgetItem(d.title),
                QTableWidgetItem(d.search),
                QTableWidgetItem(f"{d.seller} ({d.feedback_pct:g}%)" if d.feedback_pct else d.seller),
                QTableWidgetItem("; ".join(d.flags)),
            ]
            cells[C_TITLE].setData(Qt.ItemDataRole.UserRole, d.url)
            cells[C_PHOTO].setData(Qt.ItemDataRole.UserRole, d.image)
            cells[C_PHOTO].setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            for c, it in enumerate(cells):
                if d.rating == "GREAT":
                    it.setBackground(tint)
                if d.item_id in self.new_ids and c in (C_NEW, C_VALUE, C_TOTAL):
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                it.setToolTip(f"{d.title}\n\nValue {d.value}/100 = half price ({d.price_pts}) + half specs ({d.spec})\n\nSpec match {d.spec}% of ideal:\n  " + "\n  ".join(d.spec_notes) + f"\n\n{d.condition}, {', '.join(d.buying)}\n{d.url}")
                self.table.setItem(r, c, it)
        self.table.setSortingEnabled(True)
        self.table.sortItems(C_VALUE, Qt.SortOrder.DescendingOrder)
        self._load_thumbs()
        has = bool(self.deals)
        self.table.setVisible(has)
        self.empty.setVisible(not has)
        if not has:
            self.empty.setText("Nothing matched this time.")
        great = sum(1 for d in self.deals if d.rating == "GREAT")
        self.summary.setText(f"{len(self.deals)} listings, {great} great, {len(self.new_ids)} new")

    def _load_thumbs(self):
        urls = [self.table.item(r, C_PHOTO).data(Qt.ItemDataRole.UserRole) for r in range(self.table.rowCount())]
        loader = ThumbLoader(sorted({u for u in urls if u}), self)
        loader.got.connect(self._thumb_ready)
        loader.finished.connect(loader.deleteLater)
        self._thumbs = loader
        loader.start()

    def _thumb_ready(self, url: str, img: QImage):
        pm = QPixmap.fromImage(img).scaled(THUMB_W, THUMB_H, Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation)
        for r in range(self.table.rowCount()):
            it = self.table.item(r, C_PHOTO)
            if it and it.data(Qt.ItemDataRole.UserRole) == url:
                it.setIcon(QIcon(pm))

    def open_row(self, r: int):
        if r < 0:
            return
        it = self.table.item(r, C_TITLE)
        if it and it.data(Qt.ItemDataRole.UserRole):
            QDesktopServices.openUrl(QUrl(it.data(Qt.ItemDataRole.UserRole)))

    def _row_menu(self, pos):
        r = self.table.rowAt(pos.y())
        if r < 0:
            return
        m = QMenu(self)
        m.addAction(themed_icon("internet-web-browser"), "Open listing", lambda: self.open_row(r))
        m.addAction(themed_icon("edit-copy"), "Copy link", lambda: QGuiApplication.clipboard().setText(
            self.table.item(r, C_TITLE).data(Qt.ItemDataRole.UserRole)))
        m.exec(self.table.viewport().mapToGlobal(pos))

    # ---- watch
    def _watch_toggled(self, on: bool):
        if on:
            self.act_watch.setIcon(themed_icon("media-playback-pause"))
            self.scan_now()
            if self.act_watch.isChecked():
                self.next_scan = time.time() + self.cfg.get("interval_minutes", 10) * 60
        else:
            self.act_watch.setIcon(themed_icon("media-playback-start"))
            self.countdown.setText("")

    def _tick(self):
        if self.worker and self.worker.isRunning() and self.task_started:
            secs = int(time.time() - self.task_started)
            self.elapsed.setText(f"Running {secs // 60}:{secs % 60:02d}")
        else:
            self.elapsed.setText("")
        if not self.act_watch.isChecked():
            return
        left = int(self.next_scan - time.time())
        if self.worker and self.worker.isRunning():
            self.countdown.setText("")
        elif left <= 0:
            self.scan_now()
        else:
            self.countdown.setText(f"Next scan in {left // 60}:{left % 60:02d}")

    # ---- test alert, keys, telegram
    def test_alert(self):
        self._autosave_if_dirty()
        cfg = self._collect_settings()
        d = scoring.Deal("test", "Test", "Test alert: Tesla P40 24GB (not a real listing)", 250, 0, 250,
                         "https://www.ebay.com", "demo", 99.9, 1000, "US", "Used", ["FIXED_PRICE"],
                         "", "GREAT", 90, ["this is only a test"])

        def job(p):
            p(0, 2, "Sending test alert")
            errs = notify.send_alert(cfg, d)
            p(2, 2, "Done")
            return errs
        self.run_task(job, lambda errs: self._msg("Test alert", "Sent. Check Telegram and your desktop notifications."
                                                  if not errs else "\n".join(errs)), "Sending test alert")

    def test_ebay(self):
        self._autosave_if_dirty()
        cfg = self._collect_settings()

        def job(p):
            p(0, 2, "Contacting eBay")
            ebay.EbayClient(cfg["ebay_app_id"], cfg["ebay_cert_id"]).token()
            p(2, 2, "Keys accepted")
            return True
        self.run_task(job, lambda _: self._msg("eBay keys", "The keys work."), "Testing eBay keys")

    def find_chat(self):
        tok = self.f_tok.text().strip()

        def job(p):
            p(0, 2, "Checking the bot")
            name = notify.telegram_check(tok)
            p(1, 2, "Looking for your message")
            return name, notify.telegram_find_chats(tok)

        def done(r):
            name, chats = r
            if chats:
                self.f_chat.setText(str(chats[0][0]))
                self.save_settings()
                self._msg("Telegram", f"Found chat {chats[0][1]} for @{name}. Settings saved.")
            else:
                self._msg("Telegram", f"@{name} works, but it has no messages yet. "
                                      "Open the bot in Telegram, press Start, then try again.")
        self.run_task(job, done, "Checking Telegram")

    def _msg(self, title: str, text: str):
        self.status.setText(title + ": done")
        QMessageBox.information(self, title, text)

    # ---- settings / searches
    def _collect_settings(self) -> dict:
        c = dict(self.cfg)
        c.update(ebay_app_id=self.f_app.text().strip(), ebay_cert_id=self.f_cert.text().strip(),
                 telegram_token=self.f_tok.text().strip(), telegram_chat_id=self.f_chat.text().strip(),
                 interval_minutes=self.f_int.value(), desktop_notify=self.f_desk.isChecked(),
                 check_updates_on_start=self.f_upd.isChecked(), update_repo=self.f_repo.text().strip())
        return c

    SETTING_KEYS = ("ebay_app_id", "ebay_cert_id", "telegram_token", "telegram_chat_id", "interval_minutes",
                    "desktop_notify", "check_updates_on_start", "update_repo")

    def _settings_dirty(self) -> bool:
        now = self._collect_settings()
        return any(now.get(k) != self.cfg.get(k) for k in self.SETTING_KEYS)

    def _refresh_dirty(self, *_):
        if self._settings_dirty():
            self.save_note.setText("Unsaved changes. Press Save settings.")
            f = self.save_note.font()
            f.setBold(True)
            self.save_note.setFont(f)
        else:
            self.save_note.setText(self.save_note.property("saved_text") or "")
            f = self.save_note.font()
            f.setBold(False)
            self.save_note.setFont(f)

    def save_settings(self) -> bool:
        """Write the form to disk. Returns True if it worked; tells the person if it didn't."""
        new = self._collect_settings()
        try:
            config.save(new)
        except OSError as e:
            QMessageBox.warning(self, "Couldn't save settings", f"Writing {config.CONFIG_PATH} failed:\n{e}")
            return False
        self.cfg = new
        stamp = time.strftime("%H:%M:%S")
        self.save_note.setProperty("saved_text", f"Saved at {stamp}")
        self._refresh_dirty()
        self.status.setText(f"Settings saved to {config.CONFIG_PATH}")
        return True

    def revert_settings(self):
        c = self.cfg
        self.f_app.setText(c.get("ebay_app_id", ""))
        self.f_cert.setText(c.get("ebay_cert_id", ""))
        self.f_tok.setText(c.get("telegram_token", ""))
        self.f_chat.setText(c.get("telegram_chat_id", ""))
        self.f_int.setValue(int(c.get("interval_minutes", 10)))
        self.f_desk.setChecked(c.get("desktop_notify", True))
        self.f_upd.setChecked(c.get("check_updates_on_start", True))
        self.f_repo.setText(c.get("update_repo", ""))

    def _autosave_if_dirty(self):
        """Typing keys and pressing Scan or a test button should just work, so save first."""
        if self._settings_dirty():
            self.save_settings()

    def closeEvent(self, ev):
        if self.worker and self.worker.isRunning():
            self.cancel_event.set()
            self.worker.wait(4000)
        if self._settings_dirty():
            ans = QMessageBox.question(self, "Unsaved settings", "Save your settings before closing?",
                                       QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                                       | QMessageBox.StandardButton.Cancel)
            if ans == QMessageBox.StandardButton.Cancel or (
                    ans == QMessageBox.StandardButton.Save and not self.save_settings()):
                ev.ignore()
                return
        ev.accept()

    def save_searches(self):
        try:
            for r, s in enumerate(self.cfg["searches"]):
                s["enabled"] = self.stable.item(r, 0).checkState() == Qt.CheckState.Checked
                s["great"] = float(self.stable.item(r, 2).text())
                s["max"] = float(self.stable.item(r, 3).text())
        except ValueError:
            QMessageBox.warning(self, "Check the prices", "Prices must be plain numbers, such as 300.")
            return
        config.save(self.cfg)
        self.status.setText("Searches saved")

    # ---- update
    def _check_update_on_start(self):
        if not self.cfg.get("check_updates_on_start", True):
            return
        w = Worker(lambda p: updater.check(self.cfg), self)
        w.done.connect(self._update_checked)
        w.failed.connect(lambda m: None)
        w.finished.connect(w.deleteLater)
        self._startup_check = w
        w.start()

    def _update_checked(self, r):
        cur, latest, newer = r
        if newer:
            self.update_label.setText(f"Update available: {cur} to {latest}")
            self.act_update.setText(f"Update to {latest}")

    def run_update(self):
        def job(p):
            n = 7
            before = get_version()
            steps = {"i": 0}

            def step(msg):
                steps["i"] = min(steps["i"] + 1, n)
                p(steps["i"], n, msg)
            new = updater.update(self.cfg, step)
            return before, new
        self.run_task(job, self._updated, "Updating from GitHub")

    def _updated(self, r):
        before, new = r
        if updater.parse_version(new) > updater.parse_version(before):
            ans = QMessageBox.question(self, "Updated", f"Updated {before} to {new}. Restart now?")
            if ans == QMessageBox.StandardButton.Yes:
                os.execv(sys.executable, [sys.executable, "-m", "dealhunter"] + sys.argv[1:])
        else:
            self._msg("Update", f"Already on the latest version ({new}).")


def main(cfg: dict, demo: bool = False) -> int:
    QGuiApplication.setApplicationDisplayName("LLM Deal Hunter")
    app = QApplication(sys.argv[:1])
    app.setApplicationName("llm-deal-hunter")
    app.setDesktopFileName("llm-deal-hunter")
    from . import ROOT
    icon = QIcon(str(ROOT / "assets" / "icon.svg"))
    if not icon.isNull():
        app.setWindowIcon(icon)
    win = MainWindow(cfg, demo)
    win.show()
    return app.exec()
