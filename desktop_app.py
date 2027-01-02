"""
LEDit Radar - desktop app for the LEDit sales team.

Shows Greek public tenders for LED displays (screens, video walls, LED signs, scoreboards...)
from the feed that GitHub Actions publishes every 3 hours.

  * Tab 1 "Ανοιχτοί": open tenders. New ones are highlighted and announced with a Windows notification.
  * Tab 2 "Έληξαν πρόσφατα": LED-display tenders that closed in the last 90 days (who buys, what, how much).
  * Double-click (or Enter) opens the tender PDF.
  * Each salesman's "seen" list is kept on their own PC (%APPDATA%\\LEDitRadar).

Run:    python desktop_app.py
Build:  build_desktop.bat   ->  dist\\LEDit Radar.exe   (give this .exe to the salesmen)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import tkinter as tk
import tkinter.font as tkfont
import urllib.request
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

DEFAULT_FEED_URL = "https://ledit-ltd.github.io/led-radar/tenders.json"

APP_NAME = "LEDit Radar"
REFRESH_MINUTES = 30
NEW_FOR_FIRST_RUN_HOURS = 48
SPLASH_MS = 1800
DATA_DIR = Path(os.environ.get("APPDATA", Path.home())) / "LEDitRadar"
CONFIG_FILE = DATA_DIR / "config.json"
SEEN_FILE = DATA_DIR / "seen.json"
NOTIFIED_FILE = DATA_DIR / "notified.json"
CACHE_FILE = DATA_DIR / "last_feed.json"
# GitHub often skips the 3-hourly cloud run, so when the feed is older than STALE_HOURS the app
# runs the same search itself (main_app.py, ~3-5 min in the background) and shows that instead.
STALE_HOURS = 6
SCAN_RETRY_MINUTES = 60  # after a failed own search, wait this long before trying again
SCAN_DIR = DATA_DIR / "scan"  # SCAN_DIR/tenders.json = the app's own latest feed
BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))  # PyInstaller-aware
ASSETS = BASE_DIR / "assets"
LOGO_DIR = ASSETS / "logos"  # competitor logo tiles <ΑΦΜ>_<h>.png, made by tools/logo_tiles.py
LOGO_SIZES = (64, 52, 42, 34, 28, 22, 18)  # logo heights, largest first (= tools/logo_tiles.py SIZES)
LOCAL_FEED = Path(__file__).resolve().parent / "docs" / "tenders.json"

# Black theme, LEDit blue from the logo
BG = "#000000"
PANEL = "#0e0e0e"
RAISED = "#1a1a1a"
LINE = "#2a2a2a"
TEXT = "#f2f2f2"
MUTED = "#9a9a9a"
BLUE = "#2e5090"        # logo blue: filled buttons/tabs/selection (white text on it = 7.4:1)
BLUE_HI = "#4a74c9"
ON_ACCENT = "#ffffff"   # text on BLUE
NEW_BG = "#12264a"
RED = "#ff6b6b"
# Chart marks - every state stays >= 3:1 against PANEL (WCAG non-text contrast)
BAR = "#4a74c9"         # 4.27:1
BAR_DIM = "#3f62a6"     # 3.23:1 (other companies while one is selected)
BAR_SEL = "#8fb0ee"     # selected / hovered column
BAR_HOVER = "#b9cff5"   # hovered job segment
# Company cards under the chart: every logo sits on the same light card (logos are made for it)
CARD = "#eceef2"
CARD_INK = "#22242a"    # company name on a card without logo (14.6:1)
CARD_HOVER = "#ffffff"
STRIPE = "#151515"      # every other table row
FONT = "Segoe UI"
# Type scale (pt): caption 9 · body 10 · section 12 · tile 14 · title 18 · splash 34
FS_CAPTION, FS_BODY, FS_SECTION, FS_TILE, FS_TITLE, FS_SPLASH = 9, 10, 12, 14, 18, 34
# Spacing scale (px): 4 · 8 · 12 · 16 · 24 · 48
SP1, SP2, SP3, SP4, SP6, SP12 = 4, 8, 12, 16, 24, 48


# ------------------------------------------------------------------ storage / feed

def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def save_json(path: Path, value) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def feed_url() -> str:
    if os.environ.get("LED_RADAR_LOCAL") and LOCAL_FEED.exists():  # testing without GitHub
        return LOCAL_FEED.as_uri()
    return load_json(CONFIG_FILE, {}).get("feed_url") or DEFAULT_FEED_URL


def fetch_feed(url: str) -> dict:
    if url.startswith("file:"):
        with urllib.request.urlopen(url) as r:
            return json.loads(r.read().decode("utf-8"))
    sep = "&" if "?" in url else "?"
    req = urllib.request.Request(f"{url}{sep}t={int(datetime.now().timestamp())}",  # bypass Pages cache
                                 headers={"User-Agent": f"{APP_NAME}/1.1", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


# ------------------------------------------------------------------ tender PDFs (saved locally)

def documents_dir() -> Path:
    """The user's real Documents folder (follows OneDrive / folder redirection)."""
    if sys.platform == "win32":
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:  # CSIDL_PERSONAL
                return Path(buf.value)
        except Exception:
            pass
    return Path.home() / "Documents"


PDF_DIR = documents_dir() / APP_NAME / "Διακηρύξεις"


def is_pdf_link(it: dict) -> bool:
    return "/notice/attachment/" in (it.get("url") or "")


def pdf_name(it: dict) -> str:
    """'2026-12-04 – ΥΠΟΥΡΓΕΙΟ ΕΘΝΙΚΗΣ ΑΜΥΝΑΣ – 26PROC020320947.pdf' - sorts by deadline in Explorer."""
    d = parse_dt(it.get("deadline")) or parse_dt(it.get("published"))
    who = " ".join((it.get("authority") or "").split())
    who = "".join("-" if ch in '<>:"/\\|?*' or ord(ch) < 32 else ch for ch in who)[:70].strip(" .")
    parts = [d.strftime("%Y-%m-%d") if d else "", who, it["ref"]]
    return " – ".join(p for p in parts if p) + ".pdf"


def saved_pdf(it: dict) -> Path | None:
    if not PDF_DIR.exists():
        return None
    return next(iter(sorted(PDF_DIR.glob(f"*{it['ref']}.pdf"))), None)


def download_pdf(it: dict) -> Path:
    """Fetch the tender PDF from ΚΗΜΔΗΣ straight into PDF_DIR (no browser involved)."""
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    target = PDF_DIR / pdf_name(it)
    part = target.with_suffix(".part")
    last: Exception | None = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(it["url"], headers={"User-Agent": f"{APP_NAME}/1.2"})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            if not data.startswith(b"%PDF"):
                raise ValueError("ο διακομιστής δεν έστειλε PDF")
            part.write_bytes(data)
            part.replace(target)
            return target
        except Exception as e:  # network blips, 429 rate limit...
            last = e
            if attempt < 2:
                threading.Event().wait(2 * (attempt + 1))
    part.unlink(missing_ok=True)
    raise last


def open_path(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(path))  # default PDF viewer / Explorer
    else:
        webbrowser.open(path.as_uri())


# ------------------------------------------------------------------ helpers

def parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.astimezone().replace(tzinfo=None) if dt.tzinfo else dt  # -> local wall-clock time


def feed_time(data: dict) -> datetime:
    return parse_dt(data.get("updated")) or datetime.min


def money(v) -> str:
    return f"{v:,.0f} €".replace(",", ".") if v else "—"


# Legal-form words that end the useful part of a Greek company name ("ΤΕΛΜΑΚΟ ΑΕ ΠΑΡΑΓΩΓΗ ΚΑΙ..." -> "ΤΕΛΜΑΚΟ").
_LEGAL = {"ΑΕ", "ΑΝ", "ΑΕΒΕ", "ΑΒΕΕ", "ΑΕΕ", "ΕΠΕ", "ΙΚΕ", "ΟΕ", "ΕΕ", "ΜΟΝΟΠΡΟΣΩΠΗ", "ΙΔΙΩΤΙΚΗ", "ΑΝΩΝΥΜΗ",
          "ΟΜΟΡΡΥΘΜΗ", "ΕΤΕΡΟΡΡΥΘΜΗ", "ΕΤΑΙΡΕΙΑ", "ΕΤΑΙΡΙΑ", "PRIVATE", "SRL", "LTD"}
_LOOKALIKE = str.maketrans("ABEHIKMNOPTXYZ", "ΑΒΕΗΙΚΜΝΟΡΤΧΥΖ")  # Latin letters typed inside Greek names


def short_name(name: str) -> str:
    """Company name without legal form and trading description, e.g. for chart cards and tables."""
    name = (name or "").split("||")[-1].strip()
    words = name.split()
    norm = [w.replace(".", "").upper().translate(_LOOKALIKE) for w in words]
    for i in range(1, len(words)):
        w = norm[i]
        letters = ""  # legal forms written as single letters: "Ι Κ Ε", "Ε Ε", "Α.Ε."
        for x in norm[i:]:
            if len(x) != 1:
                break
            letters += x
        if (w in _LEGAL or words[i].startswith("(") or letters in _LEGAL
                or (w in ("ΚΑΙ", "Κ") and i + 1 < len(norm) and norm[i + 1] == "ΣΙΑ")):
            return " ".join(words[:i]).rstrip(" -,")
    return name


def notify(title: str, message: str) -> None:
    """Windows toast via PowerShell (no extra packages)."""
    if sys.platform != "win32":
        return
    t, m = title.replace("'", "''"), message.replace("'", "''")
    ps = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;"
        "$x = New-Object Windows.Data.Xml.Dom.XmlDocument;"
        "$x.LoadXml('<toast><visual><binding template=\"ToastGeneric\"><text></text><text></text></binding></visual></toast>');"
        f"$n = $x.GetElementsByTagName('text'); $n.Item(0).InnerText = '{t}'; $n.Item(1).InnerText = '{m}';"
        "$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe';"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app)"
        ".Show([Windows.UI.Notifications.ToastNotification]::new($x))"
    )
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                         creationflags=0x08000000)  # CREATE_NO_WINDOW
    except Exception:
        pass


_HICONS: list = []  # keep the icon handles alive for the life of the app


def sharp_window_icon(win: tk.Misc, ico: Path) -> None:
    """Set the taskbar / Alt-Tab / title-bar icon straight through Win32.

    Tk's own .ico loader uses the *last* image in the file as the large icon and
    stretches it, which blurs at 125-200 % display scaling. LoadImageW instead picks
    the frame that best matches the exact pixel size Windows asks for.
    """
    if sys.platform != "win32" or not ico.exists():
        return
    try:
        import ctypes
        u = ctypes.windll.user32
        u.LoadImageW.restype = ctypes.c_void_p
        u.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        win.update_idletasks()
        hwnd = u.GetParent(win.winfo_id())
        for which, metric in ((1, 11), (0, 49)):  # ICON_BIG <- SM_CXICON, ICON_SMALL <- SM_CXSMICON
            n = u.GetSystemMetrics(metric)
            h = u.LoadImageW(None, str(ico), 1, n, n, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
            if h:
                _HICONS.append(h)
                u.SendMessageW(hwnd, 0x80, which, h)  # WM_SETICON
    except Exception:
        pass


def dark_title_bar(win: tk.Misc) -> None:
    """Black Windows title bar (Windows 10 20H1+ / 11)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        val = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new, old)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                break
    except Exception:
        pass


def load_image(name: str) -> tk.PhotoImage | None:
    try:
        return tk.PhotoImage(file=str(ASSETS / name))
    except Exception:
        return None


class Tooltip:
    """Small delayed tooltip for icon-only controls (⚙, ‹, ›)."""

    def __init__(self, widget: tk.Misc, text: str, delay_ms: int = 450):
        self.widget, self.text, self.delay = widget, text, delay_ms
        self.tip: tk.Toplevel | None = None
        self.job = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<FocusIn>", self._schedule, add="+")
        widget.bind("<FocusOut>", self._hide, add="+")

    def _schedule(self, _e=None) -> None:
        self._hide()
        self.job = self.widget.after(self.delay, self._show)

    def _show(self) -> None:
        if self.tip or not self.widget.winfo_ismapped():
            return
        x = self.widget.winfo_rootx() + self.widget.winfo_width() // 2
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + SP1
        self.tip = tk.Toplevel(self.widget)
        self.tip.overrideredirect(True)
        self.tip.attributes("-topmost", True)
        tk.Label(self.tip, text=self.text, font=(FONT, FS_CAPTION), fg=TEXT, bg=RAISED, padx=SP2, pady=SP1,
                 highlightthickness=1, highlightbackground=LINE).pack()
        self.tip.update_idletasks()
        w = self.tip.winfo_width()
        top = self.widget.winfo_toplevel()
        right_edge = min(top.winfo_rootx() + top.winfo_width(), self.widget.winfo_screenwidth())
        x = min(max(SP1, x - w // 2), right_edge - w - SP2)  # stay inside the app window
        self.tip.geometry(f"+{x}+{y}")

    def _hide(self, _e=None) -> None:
        if self.job:
            self.widget.after_cancel(self.job)
            self.job = None
        if self.tip:
            self.tip.destroy()
            self.tip = None


def row_hover(tree: ttk.Treeview) -> None:
    """Highlight the row under the mouse and show a hand cursor over rows (they open on double-click)."""
    tree.tag_configure("hover", background=RAISED)
    state = {"row": None}

    def set_row(row):
        prev = state["row"]
        if prev == row:
            return
        if prev and tree.exists(prev):
            tree.item(prev, tags=[t for t in tree.item(prev, "tags") if t != "hover"])
        if row:
            tags = list(tree.item(row, "tags"))
            if "new" not in tags:  # keep the "new" highlight visible
                tree.item(row, tags=tags + ["hover"])
        state["row"] = row
        tree.configure(cursor="hand2" if row else "")

    tree.bind("<Motion>", lambda e: set_row(tree.identify_row(e.y) or None), add="+")
    tree.bind("<Leave>", lambda e: set_row(None), add="+")


def hand_cursors(widget: tk.Misc) -> None:
    """Hand cursor on every clickable ttk control."""
    for w in widget.winfo_children():
        if isinstance(w, (ttk.Button, ttk.Checkbutton, ttk.Notebook)):
            w.configure(cursor="hand2")
        hand_cursors(w)


# ------------------------------------------------------------------ app

def tender_category(it: dict) -> str:
    """'timing' for sports timing systems (χρονομέτρηση, shot clocks), else 'led'.

    Newer feeds carry a 'category'; older ones are classified from the first relevance reason.
    """
    if it.get("category") in ("timing", "led"):
        return it["category"]
    first = (it.get("reasons") or [""])[0]
    return "timing" if first in ("σύστημα χρονομέτρησης", "shot clock") else "led"


# Sections of the "Ανοιχτοί" tab: (tree key, heading, category)
OPEN_SECTIONS = [("open_timing", "Συστήματα χρονομέτρησης", "timing"), ("open_led", "Οθόνες LED", "led")]

COLUMNS = [  # id, heading, width, anchor
    ("new", "", 56, "center"),
    ("deadline", "Λήξη", 150, "w"),
    ("days", "Μέρες", 76, "e"),
    ("title", "Τίτλος", 380, "w"),
    ("authority", "Φορέας", 220, "w"),
    ("region", "Περιοχή", 150, "w"),
    ("budget", "Προϋπ. (χ. ΦΠΑ)", 150, "e"),
    ("source", "Πηγή", 76, "center"),
]


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.open_items: list[dict] = []
        self.recent_items: list[dict] = []
        self.recent_days = 90
        self.seen: set[str] = set(load_json(SEEN_FILE, []))
        self.notified: set[str] = set(load_json(NOTIFIED_FILE, []))
        self.first_run = not SEEN_FILE.exists()
        self.sort = {"open_timing": ("deadline", False), "open_led": ("deadline", False), "recent": ("deadline", True)}
        self.updated = ""
        self.images = {k: load_image(f) for k, f in
                       (("header", "ledit_radar_header.png"),)}
        # one hand-sized image per icon size, so Windows never blurs a big image down for the taskbar
        self.icons = [i for i in (load_image(f"ledit_icon_{n}.png") for n in (256, 48, 32, 24, 16)) if i]

        root.title(APP_NAME)
        root.configure(background=BG)
        # Column widths measured with the real fonts, so they fit at any Windows display scaling.
        body, bold = tkfont.Font(family=FONT, size=FS_BODY), tkfont.Font(family=FONT, size=FS_BODY, weight="bold")
        pad = body.measure("00")
        samples = {"new": "ΝΕΟ", "deadline": "30/11/2026 23:59", "days": "έληξε", "title": "x" * 38,
                   "authority": "x" * 22, "region": "Κεντρικός Τομέας Αθηνών", "budget": "1.234.567 €",
                   "source": "ΚΗΜΔΗΣ"}
        self.col_widths = {cid: max(bold.measure(head), body.measure(samples[cid])) + pad
                           for cid, head, _, _ in COLUMNS}
        self.row_height = body.metrics("linespace") + pad // 2
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(int(sw * 0.88), 1900), min(int(sh * 0.82), 1050)
        root.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 3}")
        root.minsize(860, 500)
        ico = ASSETS / "ledit.ico"
        if sys.platform == "win32" and ico.exists():
            # Windows: hand over the .ico so it picks the exact pixel size for the
            # taskbar / Alt-Tab at any display scaling (photo icons get rescaled and blur).
            try:
                root.iconbitmap(str(ico))
                root.iconbitmap(default=str(ico))
            except Exception:
                pass
        elif self.icons:
            root.iconphoto(True, *self.icons)
        self._style()
        self._build()
        dark_title_bar(root)
        sharp_window_icon(root, ASSETS / "ledit.ico")

        cached = load_json(CACHE_FILE, None)
        if cached:
            self._apply(cached, from_cache=True)
        self.refresh()

    # -- theme ---------------------------------------------------------------
    def _style(self) -> None:
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=TEXT, fieldbackground=PANEL, bordercolor=LINE,
                    lightcolor=LINE, darkcolor=LINE, troughcolor=PANEL, focuscolor=BLUE_HI, font=(FONT, FS_BODY))
        s.configure("TFrame", background=BG)
        s.configure("TLabel", background=BG, foreground=TEXT)
        s.configure("Muted.TLabel", background=BG, foreground=MUTED)
        s.configure("Radar.TLabel", background=BG, foreground=TEXT, font=(FONT, FS_TITLE, "bold"))
        s.configure("Empty.TLabel", background=PANEL, foreground=MUTED, font=(FONT, FS_SECTION))
        s.configure("TButton", background=RAISED, foreground=TEXT, bordercolor=LINE, padding=(SP3, SP2))
        s.map("TButton", background=[("disabled", PANEL), ("pressed", BLUE_HI), ("active", BLUE)],
              foreground=[("disabled", MUTED)])
        s.configure("Accent.TButton", background=BLUE, foreground=ON_ACCENT, bordercolor=BLUE)
        s.map("Accent.TButton", background=[("disabled", RAISED), ("pressed", BLUE), ("active", BLUE_HI)],
              foreground=[("disabled", MUTED)], bordercolor=[("disabled", LINE)])
        s.configure("TEntry", fieldbackground=RAISED, foreground=TEXT, insertcolor=TEXT, bordercolor=LINE, padding=5)
        s.configure("TCheckbutton", background=BG, foreground=TEXT, indicatorbackground=RAISED,
                    indicatorforeground=TEXT)
        s.map("TCheckbutton", background=[("active", BG)], indicatorbackground=[("selected", BLUE)])
        s.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 4, 0, 0))
        s.configure("TNotebook.Tab", background=RAISED, foreground=MUTED, padding=(SP4, SP2), bordercolor=LINE,
                    font=(FONT, FS_BODY, "bold"))
        s.map("TNotebook.Tab", background=[("selected", BLUE)], foreground=[("selected", ON_ACCENT)])
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT,
                    rowheight=self.row_height,
                    bordercolor=LINE, font=(FONT, FS_BODY))
        s.map("Treeview", background=[("selected", BLUE)], foreground=[("selected", ON_ACCENT)])
        s.configure("Treeview.Heading", background=RAISED, foreground=MUTED, bordercolor=LINE, relief="flat",
                    font=(FONT, FS_BODY, "bold"), padding=(SP2, SP2))
        s.map("Treeview.Heading", background=[("active", LINE)])
        s.configure("Vertical.TScrollbar", background=RAISED, troughcolor=PANEL, bordercolor=PANEL,
                    arrowcolor=MUTED)
        # chart scrollbar: a clearly visible thumb (grey, blue while dragged / hovered)
        s.configure("Horizontal.TScrollbar", background="#3a3a3a", troughcolor=PANEL, bordercolor=PANEL,
                    lightcolor="#3a3a3a", darkcolor="#3a3a3a", arrowcolor=TEXT, gripcount=0)
        s.map("Horizontal.TScrollbar", background=[("pressed", BLUE_HI), ("active", "#555555")])

    # -- layout --------------------------------------------------------------
    def _build(self) -> None:
        top = ttk.Frame(self.root, padding=(SP4, SP3, SP4, SP2))
        top.pack(fill="x")
        if self.images["header"]:
            ttk.Label(top, image=self.images["header"]).pack(side="left")
            ttk.Label(top, text=APP_NAME, style="Radar.TLabel").pack(side="left", padx=(SP3, 0))
        else:
            ttk.Label(top, text=APP_NAME, style="Radar.TLabel").pack(side="left")
        self.subtitle = ttk.Label(top, text="", style="Muted.TLabel")
        self.subtitle.pack(side="left", pady=(SP2, 0))
        gear = ttk.Button(top, text="⚙", width=3, command=self.settings)
        gear.pack(side="right")
        Tooltip(gear, "Ρυθμίσεις (διεύθυνση feed)")
        self.mark_btn = ttk.Button(top, text="Όλα διαβάστηκαν", command=self.mark_all_seen)
        self.mark_btn.pack(side="right", padx=SP2)
        self.refresh_btn = ttk.Button(top, text="⟳  Ανανέωση", style="Accent.TButton", command=self.refresh_all)
        self.refresh_btn.pack(side="right")

        body = ttk.Frame(self.root)
        body.pack(fill="both", expand=True)
        side = tk.Frame(body, background=PANEL, highlightthickness=0)
        side.pack(side="left", fill="y")
        content = ttk.Frame(body)
        content.pack(side="left", fill="both", expand=True)
        self.tenders_view = ttk.Frame(content)
        self.comp_view = CompetitorsView(content, self)

        # Sidebar: full panel, or a thin strip with just the "›" arrow when collapsed.
        self.side_full = tk.Frame(side, background=PANEL)
        self.side_mini = tk.Frame(side, background=PANEL)
        hide_row = tk.Frame(self.side_full, background=PANEL)
        hide_row.pack(fill="x", padx=(0, SP1), pady=(SP1, 0))
        self._arrow(hide_row, "‹", "Απόκρυψη μενού", lambda: self.set_sidebar(False)).pack(side="right")
        self._arrow(self.side_mini, "›", "Εμφάνιση μενού", lambda: self.set_sidebar(True)).pack(
            side="top", padx=SP1, pady=(SP1, 0))

        self.nav: dict[str, tk.Frame] = {}
        for key, title, sub in (("tenders", "Διαγωνισμοί", "Ανοιχτοί & πρόσφατοι"),
                                ("competitors", "Ανταγωνιστές", "Ποιος πήρε κάθε δουλειά")):
            # Keyboard-reachable nav item: Tab focuses it (blue focus ring), Enter/Space opens it.
            item = tk.Frame(self.side_full, background=PANEL, cursor="hand2", takefocus=1, highlightthickness=2,
                            highlightbackground=PANEL, highlightcolor=BLUE_HI)
            item.pack(fill="x", pady=(0 if key == "tenders" else SP1, 0))
            bar_ = tk.Frame(item, background=PANEL, width=SP1)
            bar_.pack(side="left", fill="y")
            txt = tk.Frame(item, background=PANEL)
            txt.pack(side="left", fill="x", padx=(SP3, SP6), pady=SP2)
            t1 = tk.Label(txt, text=title, font=(FONT, FS_SECTION, "bold"), fg=TEXT, bg=PANEL, anchor="w")
            t1.pack(fill="x")
            t2 = tk.Label(txt, text=sub, font=(FONT, FS_CAPTION), fg=MUTED, bg=PANEL, anchor="w")
            t2.pack(fill="x")
            for w in (item, txt, t1, t2, bar_):
                w.bind("<Button-1>", lambda e, k=key: self.show_view(k))
            item.bind("<Return>", lambda e, k=key: self.show_view(k))
            item.bind("<space>", lambda e, k=key: self.show_view(k))
            item.parts = (item, txt, t1, t2, bar_)
            self.nav[key] = item
        tk.Label(self.side_full, text="Πηγές: ΚΗΜΔΗΣ · TED · Διαύγεια", font=(FONT, FS_CAPTION), fg=MUTED,
                 bg=PANEL, wraplength=170, justify="left").pack(side="bottom", anchor="w", padx=SP4, pady=SP3)
        self.set_sidebar(not load_json(CONFIG_FILE, {}).get("sidebar_collapsed", False), save=False)

        bar = ttk.Frame(self.tenders_view, padding=(SP4, 0, SP4, SP2))
        bar.pack(fill="x")
        ttk.Label(bar, text="Αναζήτηση").pack(side="left")
        self.q = tk.StringVar()
        self.q.trace_add("write", lambda *_: self.render())
        ttk.Entry(bar, textvariable=self.q, width=42).pack(side="left", padx=(SP2, SP4))
        self.only_new = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Μόνο νέα", variable=self.only_new, command=self.render).pack(side="left")
        self.status = ttk.Label(bar, text="Φόρτωση…", style="Muted.TLabel")
        self.status.pack(side="right")

        self.nb = ttk.Notebook(self.tenders_view)
        self.nb.pack(fill="both", expand=True, padx=SP4)
        self.trees: dict[str, ttk.Treeview] = {}
        self.empty: dict[str, ttk.Label] = {}
        self.section_head: dict[str, ttk.Label] = {}
        self._active_open = "open_led"
        # "Ανοιχτοί": two sections, timing systems on top (usually short) and LED displays below.
        open_tab = ttk.Frame(self.nb)
        self.nb.add(open_tab, text="")
        for key, _title, _cat in OPEN_SECTIONS:
            timing = key == "open_timing"
            head = ttk.Label(open_tab, font=(FONT, FS_SECTION, "bold"))
            head.pack(fill="x", pady=(SP3 if timing else SP4, SP2))
            box = ttk.Frame(open_tab)
            box.pack(fill="x" if timing else "both", expand=not timing)
            self._make_tree(box, key)
            self.section_head[key] = head
        recent_tab = ttk.Frame(self.nb)
        self.nb.add(recent_tab, text="")
        self._make_tree(recent_tab, "recent")
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.show_detail())

        det = ttk.Frame(self.tenders_view, padding=(SP4, SP2, SP4, SP3))
        det.pack(fill="x")
        self.detail = tk.Text(det, height=4, wrap="word", font=(FONT, FS_BODY), relief="flat", background=PANEL,
                              foreground=TEXT, insertbackground=TEXT, highlightthickness=1,
                              highlightbackground=LINE, padx=SP3, pady=SP2)
        self.detail.pack(side="left", fill="x", expand=True)
        self.detail.configure(state="disabled")
        btns = ttk.Frame(det)
        btns.pack(side="right", padx=(SP3, 0))
        ttk.Button(btns, text="Άνοιγμα διακήρυξης", style="Accent.TButton", command=self.open_selected).pack(fill="x")
        ttk.Button(btns, text="Αντιγραφή link", command=self.copy_link).pack(fill="x", pady=SP2)
        folder_btn = ttk.Button(btns, text="Φάκελος PDF", command=self.open_pdf_folder)
        folder_btn.pack(fill="x")
        Tooltip(folder_btn, f"Οι διακηρύξεις αποθηκεύονται στο:\n{PDF_DIR}")
        self.show_view("tenders")
        hand_cursors(self.root)

    def _make_tree(self, parent, key: str) -> ttk.Treeview:
        tree = ttk.Treeview(parent, columns=[c[0] for c in COLUMNS], show="headings", selectmode="browse")
        for cid, head, width, anchor in COLUMNS:
            tree.heading(cid, text=head, command=lambda c=cid, k=key: self.sort_by(k, c))
            w = self.col_widths[cid]
            tree.column(cid, width=w, minwidth=min(w, self.col_widths["new"]),
                        anchor=anchor, stretch=cid in ("title", "authority"))
        if key == "recent":
            tree.configure(displaycolumns=[c[0] for c in COLUMNS if c[0] != "new"])
        vs = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vs.set)
        tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        tree.tag_configure("new", background=NEW_BG, foreground=ON_ACCENT, font=(FONT, FS_BODY, "bold"))
        tree.tag_configure("urgent", foreground=RED)
        tree.tag_configure("closed", foreground=MUTED)
        tree.bind("<Double-1>", lambda e: self.open_selected())
        tree.bind("<Return>", lambda e: self.open_selected())
        tree.bind("<<TreeviewSelect>>", lambda e, k=key: self._on_select(k))
        row_hover(tree)
        self.trees[key] = tree
        self.empty[key] = ttk.Label(parent, style="Empty.TLabel", anchor="center", justify="center")
        return tree

    def _on_select(self, key: str) -> None:
        """One selection across the two "Ανοιχτοί" tables: picking a row in one clears the other."""
        if key.startswith("open") and self.trees[key].selection():
            self._active_open = key
            for other, _t, _c in OPEN_SECTIONS:
                if other != key and self.trees[other].selection():
                    self.trees[other].selection_remove(*self.trees[other].selection())
        self.show_detail()

    def _arrow(self, parent, glyph: str, hint: str, command) -> tk.Label:
        """Small keyboard-reachable arrow button for collapsing/expanding the sidebar."""
        b = tk.Label(parent, text=glyph, font=(FONT, FS_TITLE, "bold"), fg=MUTED, bg=PANEL, cursor="hand2",
                     padx=SP2, pady=0, takefocus=1, highlightthickness=2, highlightbackground=PANEL,
                     highlightcolor=BLUE_HI)
        b.bind("<Button-1>", lambda e: command())
        b.bind("<Return>", lambda e: command())
        b.bind("<space>", lambda e: command())
        b.bind("<Enter>", lambda e: b.configure(fg=TEXT, bg=RAISED), add="+")
        b.bind("<Leave>", lambda e: b.configure(fg=MUTED, bg=PANEL), add="+")
        Tooltip(b, hint)
        return b

    # -- busy state (Ανανέωση is locked while anything is loading) -------------
    def begin_busy(self) -> None:
        self._busy = getattr(self, "_busy", 0) + 1
        self.refresh_btn.state(["disabled"])
        self.refresh_btn.configure(text="⟳  Ενημέρωση…", cursor="watch")

    def end_busy(self) -> None:
        self._busy = max(0, getattr(self, "_busy", 0) - 1)
        if self._busy == 0:
            self.refresh_btn.state(["!disabled"])
            self.refresh_btn.configure(text="⟳  Ανανέωση", cursor="hand2")

    def set_sidebar(self, show: bool, save: bool = True) -> None:
        if show:
            self.side_mini.pack_forget()
            self.side_full.pack(fill="y", expand=True)
        else:
            self.side_full.pack_forget()
            self.side_mini.pack(fill="y", expand=True)
        if save:
            cfg = load_json(CONFIG_FILE, {})
            cfg["sidebar_collapsed"] = not show
            save_json(CONFIG_FILE, cfg)

    def show_view(self, key: str) -> None:
        self.view = key
        for k, item in self.nav.items():
            on = k == key
            for w in item.parts:
                w.configure(background=RAISED if on else PANEL)
            item.configure(highlightbackground=RAISED if on else PANEL)
            item.parts[-1].configure(background=BLUE if on else PANEL)  # left accent bar
        if key == "tenders":
            self.comp_view.pack_forget()
            self.tenders_view.pack(fill="both", expand=True)
            self.subtitle.configure(text="   Διαγωνισμοί δημοσίου για οθόνες LED & συστήματα χρονομέτρησης")
            self.mark_btn.pack(side="right", padx=SP2, before=self.refresh_btn)
        else:
            self.tenders_view.pack_forget()
            self.comp_view.pack(fill="both", expand=True)
            self.subtitle.configure(text="   Ποιος πήρε κάθε δουλειά οθονών LED · Διαύγεια")
            self.mark_btn.pack_forget()
            self.comp_view.ensure_loaded()

    def refresh_all(self) -> None:
        self.refresh()
        if self.comp_view.loaded:
            self.comp_view.load(force=True)

    # -- data ----------------------------------------------------------------
    def refresh(self) -> None:
        if getattr(self, "_loading", False):
            return
        self._loading = True
        self.status.configure(text="Ενημέρωση…")
        self.begin_busy()
        url = feed_url()

        def done(data=None, err=None):
            self._loading = False
            self.end_busy()
            if data is not None:
                self.load_error = None
                self._apply(data)
                self._maybe_scan(data)
            else:
                self.load_error = err
                self.status.configure(text="Χωρίς σύνδεση — " + ("εμφανίζονται τα τελευταία αποθηκευμένα"
                                                               if self.open_items or self.recent_items
                                                               else "νέα προσπάθεια σε λίγο"))
                self.render()

        def work():
            try:
                data = fetch_feed(url)
            except Exception as e:
                data, err = None, str(e)
            own = load_json(SCAN_DIR / "tenders.json", None)
            if own and (data is None or feed_time(own) > feed_time(data)):
                data = own  # our own search is newer than the published feed
            self.root.after(0, lambda: done(data=data) if data is not None else done(err=err))

        threading.Thread(target=work, daemon=True).start()
        if getattr(self, "_timer", None):
            self.root.after_cancel(self._timer)
        self._timer = self.root.after(REFRESH_MINUTES * 60_000, self.refresh)

    def _maybe_scan(self, data: dict) -> None:
        """Feed older than STALE_HOURS -> run the tender search here, in the background."""
        if getattr(self, "_scanning", False) or datetime.now() - feed_time(data) < timedelta(hours=STALE_HOURS):
            return
        last = getattr(self, "_scan_failed_at", None)
        if last and datetime.now() - last < timedelta(minutes=SCAN_RETRY_MINUTES):
            return
        self._scanning = True
        self.render()
        base = dict(data)

        def work():
            try:
                import argparse
                import main_app
                SCAN_DIR.mkdir(parents=True, exist_ok=True)
                # seed with the current feed, so "first seen" (= the ΝΕΟ badge) carries over
                (SCAN_DIR / "tenders.json").write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
                main_app.run_once(argparse.Namespace(
                    days=base.get("recent_days") or 90, all=False, min_budget=0, min_score=60, region=None,
                    no_ted=False, max_pages=10, feed=str(SCAN_DIR)))
                result = json.loads((SCAN_DIR / "tenders.json").read_text(encoding="utf-8"))
                self.root.after(0, lambda: scanned(result))
            except Exception:
                self.root.after(0, lambda: scanned(None))

        def scanned(result):
            self._scanning = False
            if result is not None and feed_time(result) > feed_time(base):
                self._scan_failed_at = None
                self._apply(result)
            else:
                self._scan_failed_at = datetime.now()
                self.render()

        threading.Thread(target=work, daemon=True).start()

    def _apply(self, data: dict, from_cache: bool = False) -> None:
        self.open_items = data.get("tenders", [])
        self.recent_items = data.get("recent", [])
        self.recent_days = data.get("recent_days", 90)
        self.updated = data.get("updated", "")
        if not from_cache:
            save_json(CACHE_FILE, data)
        if self.first_run and self.open_items:
            cutoff = datetime.now() - timedelta(hours=NEW_FOR_FIRST_RUN_HOURS)
            for it in self.open_items:
                fs = parse_dt(it.get("first_seen"))
                if not fs or fs < cutoff:
                    self.seen.add(it["id"])
            self.first_run = False
            save_json(SEEN_FILE, sorted(self.seen))

        fresh = [it for it in self.open_items if it["id"] not in self.seen and it["id"] not in self.notified]
        if fresh and not from_cache:
            top = fresh[0]
            cats = {tender_category(it) for it in fresh}
            what = {"timing"} == cats and "χρονομέτρησης" or {"led"} == cats and "οθονών LED" or "LED & χρονομέτρησης"
            notify(f"{len(fresh)} νέοι διαγωνισμοί {what}", f"{top['title'][:110]} — {top['authority'][:50]}")
            self.notified |= {it["id"] for it in fresh}
            save_json(NOTIFIED_FILE, sorted(self.notified))
        self.render()

    # -- table ---------------------------------------------------------------
    def sort_by(self, key: str, col: str) -> None:
        cur, rev = self.sort[key]
        self.sort[key] = (col, (not rev) if cur == col else col in ("budget", "new"))
        self.render()

    def _sort_value(self, it: dict, col: str):
        if col in ("deadline", "days"):
            return it.get("deadline") or "9999"
        if col == "budget":
            return it.get("budget") or 0
        if col == "new":
            return it["id"] not in self.seen
        return (it.get(col) or "").lower()

    def _fill(self, key: str, items: list[dict]) -> int:
        tree = self.trees[key]
        q = self.q.get().strip().lower()
        rows = [it for it in items
                if not q or q in " ".join(str(it.get(f, "")) for f in ("title", "authority", "region", "ref")).lower()]
        if key.startswith("open") and self.only_new.get():
            rows = [it for it in rows if it["id"] not in self.seen]
        col, rev = self.sort[key]
        rows.sort(key=lambda it: self._sort_value(it, col), reverse=rev)
        sel = tree.selection()
        tree.delete(*tree.get_children())
        today = datetime.now().date()
        for it in rows:
            dl = parse_dt(it.get("deadline"))
            days = (dl.date() - today).days if dl else None
            tags = []
            if key == "recent":
                tags.append("closed")
            else:
                if it["id"] not in self.seen:
                    tags.append("new")
                if days is not None and days <= 3:
                    tags.append("urgent")
            tree.insert("", "end", iid=it["id"], tags=tags, values=(
                "ΝΕΟ" if "new" in tags else "",
                (dl.strftime("%d/%m/%Y") if key == "recent" else dl.strftime("%d/%m/%Y %H:%M")) if dl else "—",
                "έληξε" if key == "recent" else ("" if days is None else days),
                it.get("title", ""), it.get("authority", ""), it.get("region", ""),
                money(it.get("budget")), it.get("source", ""),
            ))
        if sel and tree.exists(sel[0]):
            tree.selection_set(sel[0])
        return len(rows)

    def render(self) -> None:
        counts = {}
        for key, title, cat in OPEN_SECTIONS:
            items = [it for it in self.open_items if tender_category(it) == cat]
            counts[key] = self._fill(key, items)
            new_n = sum(1 for it in items if it["id"] not in self.seen)
            self.section_head[key].configure(text=f"{title}  ·  {len(items)}" + (f"  ·  {new_n} νέοι" if new_n else ""))
        # the timing table is usually short: size it to its rows (it scrolls past 6)
        self.trees["open_timing"].configure(height=max(2, min(counts["open_timing"], 6)))
        counts["recent"] = self._fill("recent", self.recent_items)
        new_count = sum(1 for it in self.open_items if it["id"] not in self.seen)
        self.nb.tab(0, text=f"  Ανοιχτοί ({len(self.open_items)})  " + (f"• {new_count} νέοι  " if new_count else ""))
        self.nb.tab(1, text=f"  Έληξαν πρόσφατα ({len(self.recent_items)})  ")

        msgs = {
            "open_timing": "Κανένας ανοιχτός διαγωνισμός για συστήματα χρονομέτρησης αυτή τη στιγμή.",
            "open_led": ("Κανένας ανοιχτός διαγωνισμός για οθόνες LED αυτή τη στιγμή.\n"
                         "Η λίστα ελέγχεται αυτόματα κάθε 3 ώρες — θα ειδοποιηθείς μόλις βγει νέος.\n\n"
                         "Δες την καρτέλα «Έληξαν πρόσφατα» για τους διαγωνισμούς των τελευταίων μηνών."),
            "recent": "Δεν υπάρχουν διαγωνισμοί που έληξαν πρόσφατα.",
        }
        if getattr(self, "load_error", None) and not self.open_items and not self.recent_items:
            msgs = {k: ("Δεν ήταν δυνατή η σύνδεση με τον διακομιστή.\n"
                        "Έλεγξε τη σύνδεση στο internet και πάτα «Ανανέωση» — "
                        f"γίνεται και αυτόματη νέα προσπάθεια κάθε {REFRESH_MINUTES} λεπτά.") for k in msgs}
            msgs["open_timing"] = "Χωρίς σύνδεση."
        for key, n in counts.items():
            lbl = self.empty[key]
            if n == 0:
                q = self.q.get().strip()
                lbl.configure(text=msgs[key] if not q else f"Κανένα αποτέλεσμα για «{q}»." + (
                    "" if key == "open_timing" else "\nΔοκίμασε άλλη λέξη (φορέα, περιοχή, κωδικό) ή καθάρισε την αναζήτηση."))
                off = self.row_height + 8
                lbl.place(relx=0, rely=0, relwidth=1, relheight=1, y=off, height=-off)
            else:
                lbl.place_forget()

        # Open on the tab that has something to show: recent tenders when nothing is open, and
        # jump back to "Ανοιχτοί" as soon as an open tender appears.
        has_open = bool(self.open_items)
        if has_open != getattr(self, "_had_open", None):
            self.nb.select(0 if has_open or not self.recent_items else 1)
            self._had_open = has_open

        upd = parse_dt(self.updated)
        self.status.configure(text=f"Τελευταίος έλεγχος: {upd.strftime('%d/%m %H:%M') if upd else '—'}"
                                   + (" · ψάχνω για νέους διαγωνισμούς…" if getattr(self, "_scanning", False) else ""))

    def _current(self) -> tuple[str, ttk.Treeview]:
        if self.nb.index(self.nb.select()) != 0:
            return "recent", self.trees["recent"]
        key = self._active_open
        if not self.trees[key].selection():  # fall back to whichever open table has a selection
            key = next((k for k, _t, _c in OPEN_SECTIONS if self.trees[k].selection()), key)
        return key, self.trees[key]

    def _selected(self) -> dict | None:
        key, tree = self._current()
        sel = tree.selection()
        items = self.open_items if key.startswith("open") else self.recent_items
        return next((it for it in items if sel and it["id"] == sel[0]), None)

    def show_detail(self) -> None:
        it = self._selected()
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        if it:
            self.detail.insert("end", it["title"] + "\n")
            self.detail.insert("end", f"{it['authority']} · {it.get('region') or ''}\n")
            self.detail.insert("end", f"{it.get('procedure') or ''} · {it['source']} {it['ref']} · "
                                      f"Προϋπ.: {money(it.get('budget'))}\n")
            have = saved_pdf(it) if is_pdf_link(it) else None
            self.detail.insert("end", f"Αποθηκευμένη: {have}" if have else it["url"])
        else:
            self.detail.insert("end", "Επίλεξε έναν διαγωνισμό για λεπτομέρειες · διπλό κλικ ανοίγει τη διακήρυξη.")
        self.detail.configure(state="disabled")

    def mark_seen(self, ids) -> None:
        ids = set(ids)
        if ids <= self.seen:  # nothing new: skip the re-render (keeps the status line as it is)
            return
        self.seen |= ids
        save_json(SEEN_FILE, sorted(self.seen))
        self.render()

    def open_selected(self) -> None:
        it = self._selected()
        if not it:
            return
        self.mark_seen([it["id"]])
        if not is_pdf_link(it):  # TED notices are web pages
            webbrowser.open(it["url"])
            return
        have = saved_pdf(it)
        if have:  # downloaded before: open the local copy, no internet needed
            open_path(have)
            return
        self._downloading = getattr(self, "_downloading", set())
        if it["ref"] in self._downloading:
            return
        self._downloading.add(it["ref"])
        before = self.status.cget("text")
        self.status.configure(text=f"Λήψη διακήρυξης {it['ref']}…")
        self.root.configure(cursor="watch")

        def done(path=None, err=None):
            self._downloading.discard(it["ref"])
            if not self._downloading:
                self.root.configure(cursor="")
            self.status.configure(text=before)
            if path:
                open_path(path)
                self.show_detail()
            elif messagebox.askyesno(APP_NAME, "Δεν ήταν δυνατή η λήψη της διακήρυξης.\n\n"
                                     f"{err}\n\nΝα ανοίξει στον browser;", parent=self.root):
                webbrowser.open(it["url"])

        def work():
            try:
                path = download_pdf(it)
                self.root.after(0, lambda: done(path=path))
            except Exception as e:
                msg = str(e)
                self.root.after(0, lambda: done(err=msg))

        threading.Thread(target=work, daemon=True).start()

    def open_pdf_folder(self) -> None:
        PDF_DIR.mkdir(parents=True, exist_ok=True)
        open_path(PDF_DIR)

    def copy_link(self) -> None:
        it = self._selected()
        if it:
            self.root.clipboard_clear()
            self.root.clipboard_append(it["url"])

    def mark_all_seen(self) -> None:
        self.mark_seen(it["id"] for it in self.open_items)

    def settings(self) -> None:
        cur = feed_url()
        url = simpledialog.askstring(APP_NAME, "Διεύθυνση feed (tenders.json):", initialvalue=cur, parent=self.root)
        if url and url != cur:
            cfg = load_json(CONFIG_FILE, {})
            cfg["feed_url"] = url.strip()
            save_json(CONFIG_FILE, cfg)
            messagebox.showinfo(APP_NAME, "Αποθηκεύτηκε. Γίνεται ανανέωση.")
            self.refresh()


COMP_CACHE_FILE = DATA_DIR / "last_competitors.json"
JOB_COLUMNS = [("date", "Ημ/νία", "30/11/2026"), ("company", "Εταιρεία", "x" * 20),
               ("subject", "Δουλειά", "x" * 40), ("org", "Φορέας", "x" * 20), ("amount", "Ποσό (€)", "1.234.567 €")]


def competitors_url() -> str:
    url = feed_url()
    return url.rsplit("/", 1)[0] + "/competitors.json"


def nice_max(v: float) -> float:
    if v <= 0:
        return 1
    p = 10 ** len(str(int(v))) / 10
    for m in (1, 2, 2.5, 3, 4, 5, 6, 8, 10):  # e.g. 564k -> 600k (not 1M): the leader fills the chart
        if m * p >= v:
            return m * p
    return 10 * p


class CompetitorsView(ttk.Frame):
    """Who wins LED-display jobs: bar chart of companies + table of every awarded job (Διαύγεια)."""

    SLOT_LINES = 5.5  # width of one company column, in text line-heights (scales with Windows DPI)

    def __init__(self, parent, app: "App"):
        super().__init__(parent)
        self.app = app
        self.data: dict = {}
        self.loaded = False
        self.metric = "total"
        self.selected: str | None = None
        self.hover: int | None = None
        self.cols: list = []
        self.segs: list = []
        self._mx = self._my = 0
        self._logos: dict[tuple[str, int], tk.PhotoImage | None] = {}
        self.body = tkfont.Font(family=FONT, size=FS_BODY)
        self.bold = tkfont.Font(family=FONT, size=FS_BODY, weight="bold")
        self.card_font = tkfont.Font(family=FONT, size=FS_CAPTION - 1, weight="bold")
        self._build()

    # -- layout ----------------------------------------------------------------
    def _build(self) -> None:
        tiles = ttk.Frame(self, padding=(SP4, 0, SP4, SP3))
        tiles.pack(fill="x")
        self.tile_vals = {}
        for key, label in (("companies", "εταιρείες"), ("jobs", "δουλειές (αναθέσεις)"),
                           ("total", "συνολική αξία, όπως δηλώθηκε")):
            t = tk.Frame(tiles, background=RAISED, highlightthickness=1, highlightbackground=LINE)
            t.pack(side="left", padx=(0, SP3), ipadx=SP2, ipady=0)
            v = tk.Label(t, text="—", font=(FONT, FS_TILE, "bold"), fg=TEXT, bg=RAISED, anchor="w")
            v.pack(fill="x", padx=SP2, pady=(SP1, 0))
            tk.Label(t, text=label, font=(FONT, FS_CAPTION), fg=MUTED, bg=RAISED, anchor="w").pack(fill="x", padx=SP2, pady=(0, SP1))
            self.tile_vals[key] = v
        self.status = ttk.Label(tiles, text="", style="Muted.TLabel", justify="right")
        self.status.pack(side="right", anchor="s")

        ctl = ttk.Frame(self, padding=(SP4, 0, SP4, SP2))
        ctl.pack(fill="x")
        ttk.Label(ctl, text="Γράφημα:").pack(side="left")
        self.m_buttons = {}
        for key, label in (("total", "Αξία €"), ("jobs", "Πλήθος δουλειών")):
            b = ttk.Button(ctl, text=label, command=lambda k=key: self.set_metric(k))
            b.pack(side="left", padx=(SP2, 0))
            self.m_buttons[key] = b
        ttk.Label(ctl, text="Αναζήτηση").pack(side="left", padx=(SP6, 0))
        self.q = tk.StringVar()
        self.q.trace_add("write", lambda *_: self.fill_jobs())
        ttk.Entry(ctl, textvariable=self.q, width=34).pack(side="left", padx=SP2)
        self.clear_btn = ttk.Button(ctl, text="✕  Όλες οι εταιρείες", command=lambda: self.select(None))

        panes = ttk.Panedwindow(self, orient="vertical")
        panes.pack(fill="both", expand=True, padx=SP4, pady=(0, SP3))
        self.panes = panes
        self._sash_set = False

        def place_sash(_e=None):  # chart gets ~60% of the height (the first time the view is shown)
            h = panes.winfo_height()
            if not self._sash_set and h > 200:
                panes.sashpos(0, int(h * 0.6))
                self._sash_set = True
        panes.bind("<Configure>", place_sash, add="+")

        left = tk.Frame(panes, background=PANEL, highlightthickness=1, highlightbackground=LINE)
        self.chart_title = tk.Label(left, text="", font=(FONT, FS_SECTION, "bold"), fg=TEXT, bg=PANEL, anchor="w")
        self.chart_title.pack(fill="x", padx=SP3, pady=(SP2, 0))
        tk.Label(left, text="Κάθε κομμάτι της στήλης = μία δουλειά · κλικ σε εταιρεία για τις δουλειές της",
                 font=(FONT, FS_CAPTION), fg=MUTED, bg=PANEL, anchor="w").pack(fill="x", padx=SP3)
        # y-axis stays put on the left; the columns scroll sideways under it (all companies are drawn)
        plot = tk.Frame(left, background=PANEL)
        plot.pack(fill="both", expand=True, padx=SP2, pady=SP2)
        plot.columnconfigure(1, weight=1)
        plot.rowconfigure(0, weight=1)
        self.axis = tk.Canvas(plot, background=PANEL, highlightthickness=0,
                              width=self.body.measure("12,5M €") + SP3)
        self.axis.grid(row=0, column=0, sticky="ns")
        self.canvas = tk.Canvas(plot, background=PANEL, highlightthickness=0, cursor="hand2")
        self.canvas.grid(row=0, column=1, sticky="nsew")
        self.hbar = ttk.Scrollbar(plot, orient="horizontal", command=self._xview)
        self.hbar.grid(row=1, column=1, sticky="ew", pady=(SP1, 0))
        self.canvas.configure(xscrollcommand=self.hbar.set)
        self.canvas.bind("<Configure>", lambda e: self.draw())
        self.canvas.bind("<Motion>", self.on_motion)
        self.canvas.bind("<Leave>", lambda e: self.set_hover(None))
        self.canvas.bind("<Button-1>", self.on_click)
        for w in (self.canvas, self.axis):  # wheel / shift+wheel / touchpad swipe -> scroll sideways
            w.bind("<MouseWheel>", self._on_wheel)
            w.bind("<Shift-MouseWheel>", self._on_wheel)
        self.canvas.bind("<Left>", lambda e: self._xview("scroll", -3, "units"))
        self.canvas.bind("<Right>", lambda e: self._xview("scroll", 3, "units"))
        self.canvas.bind("<Button-1>", lambda e: self.canvas.focus_set(), add="+")  # then ← / → scroll

        right = ttk.Frame(panes)
        title_row = ttk.Frame(right)
        title_row.pack(fill="x", pady=(SP3, SP2))
        self.title_logo = tk.Label(title_row, background=CARD, padx=SP2, pady=SP1)  # shown when a company is selected
        self.jobs_title = ttk.Label(title_row, text="", font=(FONT, FS_SECTION, "bold"))
        self.jobs_title.pack(side="left", fill="x")
        tf = ttk.Frame(right)
        tf.pack(fill="both", expand=True)
        ttk.Style().configure("Jobs.Treeview", rowheight=self.app.row_height + SP2)  # a bit more air per row
        self.tree = ttk.Treeview(tf, columns=[c[0] for c in JOB_COLUMNS], show="headings", selectmode="browse",
                                 style="Jobs.Treeview")
        pad = self.body.measure("00")
        self._job_min_w = {}
        for cid, head, sample in JOB_COLUMNS:
            w = max(self.bold.measure(head), self.body.measure(sample)) + pad
            self._job_min_w[cid] = w
            anchor = "e" if cid == "amount" else "w"
            self.tree.heading(cid, text=head, anchor=anchor, command=lambda c=cid: self.sort_jobs(c))
            self.tree.column(cid, width=w, minwidth=min(w, 80), stretch=False, anchor=anchor)
        self.tree.tag_configure("odd", background=STRIPE)  # zebra rows (before row_hover, so hover wins)
        self.tree.bind("<Configure>", lambda e: self._size_job_columns(e.width), add="+")
        vs = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vs.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda e: self.open_job())
        self.tree.bind("<Return>", lambda e: self.open_job())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.show_job())
        self.jobs_empty = ttk.Label(tf, style="Empty.TLabel", anchor="center", justify="center")
        row_hover(self.tree)
        self.job_detail = tk.Label(right, text="Διπλό κλικ σε δουλειά → η απόφαση στη Διαύγεια", font=(FONT, FS_CAPTION),
                                   fg=MUTED, bg=BG, anchor="w", justify="left", wraplength=900)
        self.job_detail.pack(fill="x", pady=(SP2, 0))
        self.job_sort = ("date", True)

        panes.add(left, weight=3)
        panes.add(right, weight=2)
        self._paint_metric_buttons()

    # -- data ------------------------------------------------------------------
    def ensure_loaded(self) -> None:
        if not self.loaded:
            cached = load_json(COMP_CACHE_FILE, None)
            if cached:
                self.apply(cached)
            self.load()

    def load(self, force: bool = False) -> None:
        if getattr(self, "_loading", False):
            return
        self.loaded = self._loading = True
        self.status.configure(text="Φόρτωση από Διαύγεια…")
        self.app.begin_busy()
        url = competitors_url()

        def done(data=None):
            self._loading = False
            self.app.end_busy()
            if data is not None:
                self.apply(data)
            else:
                self.status.configure(text="Χωρίς σύνδεση — " + ("εμφανίζονται τα τελευταία αποθηκευμένα"
                                                               if self.data else "πάτα «Ανανέωση» για νέα προσπάθεια"))
                if not self.data:
                    self.fill_jobs()

        def work():
            try:
                data = fetch_feed(url)
                save_json(COMP_CACHE_FILE, data)
                self.after(0, lambda: done(data))
            except Exception:
                self.after(0, lambda: done(None))

        threading.Thread(target=work, daemon=True).start()

    def apply(self, data: dict) -> None:
        self.data = data
        comps = data.get("companies", [])
        jobs = data.get("awards", [])
        self.tile_vals["companies"].configure(text=str(len(comps)))
        self.tile_vals["jobs"].configure(text=str(len(jobs)))
        self.tile_vals["total"].configure(text=money(sum(c.get("total") or 0 for c in comps)))
        since, upd = parse_dt(data.get("since")), parse_dt(data.get("updated"))
        self.status.configure(text=f"Διαύγεια από {since:%d/%m/%Y}" if since else "Διαύγεια")
        if upd:
            self.status.configure(text=self.status.cget("text") + f" · ενημέρωση {upd:%d/%m %H:%M}")
        self.draw()
        self.canvas.xview_moveto(0)  # start at the biggest company
        self.fill_jobs()

    # -- chart -----------------------------------------------------------------
    def key_of(self, c: dict) -> str:
        return c.get("afm") or c.get("name", "")

    def logo(self, afm: str | None, h: int = LOGO_SIZES[0]) -> tk.PhotoImage | None:
        """Company logo tile assets/logos/<ΑΦΜ>_<h>.png (made by tools/logo_tiles.py), or None."""
        if not afm:
            return None
        key = (afm, h)
        if key not in self._logos:
            path = LOGO_DIR / f"{afm}_{h}.png"
            try:
                self._logos[key] = tk.PhotoImage(file=str(path)) if path.exists() else None
            except tk.TclError:
                self._logos[key] = None
        return self._logos[key]

    def _card_logo(self, afm: str | None, max_w: float, max_h: float) -> tk.PhotoImage | None:
        """Largest logo size that fits inside a company card's content box."""
        for h in LOGO_SIZES:
            img = self.logo(afm, h) if h <= max_h else None
            if img is not None and img.width() <= max_w:
                return img
        return None

    def _two_lines(self, text: str, max_w: float) -> str:
        """Wrap a name into at most two lines of max_w px (caption font), ellipsis if it is longer."""
        f, lines, words = self.card_font, [], text.split()

        def clip(s: str) -> str:
            while len(s) > 1 and f.measure(s + "…") > max_w:
                s = s[:-1]
            return s.rstrip() + "…"

        while words and len(lines) < 2:
            line = words.pop(0)
            while words and f.measure(line + " " + words[0]) <= max_w:
                line += " " + words.pop(0)
            lines.append(clip(line) if f.measure(line) > max_w else line)
        if words and not lines[-1].endswith("…"):
            lines[-1] = clip(lines[-1])
        return "\n".join(lines)

    @staticmethod
    def _round_rect(c: tk.Canvas, x0, y0, x1, y1, r, **kw) -> int:
        pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
               x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        return c.create_polygon(pts, smooth=True, **kw)

    def set_metric(self, m: str) -> None:
        self.metric = m
        self._paint_metric_buttons()
        self.draw()
        self.canvas.xview_moveto(0)  # new order -> back to the leader

    def _paint_metric_buttons(self) -> None:
        for k, b in self.m_buttons.items():
            b.configure(style="Accent.TButton" if k == self.metric else "TButton")

    def _jobs_of(self, comp: dict) -> list[dict]:
        k = self.key_of(comp)
        jobs = [j for j in self.data.get("awards", []) if (j.get("afm") or j.get("company")) == k]
        return sorted(jobs, key=lambda j: j.get("date") or "")  # oldest at the bottom of the column

    def draw(self) -> None:
        """Stacked columns: one column per company, one segment per job (its money), total on top."""
        c, ax = self.canvas, self.axis
        c.delete("all")
        ax.delete("all")
        comps = list(self.data.get("companies", []))  # all of them; no declared amount -> "—" at the end
        comps.sort(key=lambda x: (-(x.get(self.metric) or 0), -(x.get("jobs") or 0)))
        self.chart_title.configure(text=f"Όλες οι εταιρείες ({len(comps)}) · "
                                        f"{'χρήματα ανά δουλειά και σύνολο' if self.metric == 'total' else 'δουλειές ανά εταιρεία'}"
                                        " · κύλιση με τη ροδέλα")
        self.cols, self.segs = [], []
        if not comps:
            c.configure(scrollregion=(0, 0, c.winfo_width(), c.winfo_height()))
            c.create_text(max(c.winfo_width(), 200) // 2, 60, fill=MUTED, font=self.body,
                          text="Φόρτωση…" if not self.data else "Δεν υπάρχουν δεδομένα")
            return
        W, H = c.winfo_width(), c.winfo_height()
        lh = self.body.metrics("linespace")
        # Every company gets a fixed-width column; when they don't fit, the chart scrolls sideways.
        x0 = SP2
        slot = max(lh * self.SLOT_LINES, (W - x0 - SP3) / len(comps))
        x1 = x0 + slot * len(comps)
        c.configure(scrollregion=(0, 0, x1 + SP3, H))
        # One row of equal company cards under the columns: logo, or the short name in two lines.
        card_gap = max(SP1, min(SP3, slot * 0.06))
        card_w = slot - card_gap
        min_card_h = self.card_font.metrics("linespace") * 2 + SP3
        card_h = int(max(min_card_h, min(card_w * 0.5, H * 0.2, 88)))
        top, bottom = lh * 1.6, H - card_h - SP3 - SP2
        col_w = max(10, min(slot * 0.62, lh * 4))
        vmax = nice_max(max((x.get(self.metric) or 0) for x in comps) or 1)
        yv = lambda v: bottom - (bottom - top) * v / vmax
        aw = int(ax.cget("width"))
        for i in range(5):  # recessive grid (scrolls) + y labels (fixed strip on the left)
            v = vmax * i / 4
            gy = yv(v)
            c.create_line(x0, gy, x1, gy, fill=LINE)
            ax.create_text(aw - SP2, gy, text=self._fmt_axis(v), fill=MUTED, font=self.body, anchor="e")
        for ci, comp in enumerate(comps):
            cx = x0 + slot * (ci + 0.5)
            k = self.key_of(comp)
            sel = k == self.selected
            dim = self.selected and not sel
            hov_col = self.hover is not None and self.hover[0] == ci
            base = BAR_DIM if dim else BAR
            acc = 0.0
            for j in self._jobs_of(comp):
                v = (j.get("amount") or 0) if self.metric == "total" else 1
                if v <= 0:
                    continue
                ya, yb = yv(acc + v), yv(acc)
                acc += v
                gap = 1 if yb - ya > 4 else 0  # 2px surface gap between stacked jobs
                hov_seg = self.hover == (ci, j.get("ada"))
                fill = BAR_HOVER if hov_seg else (BAR_SEL if sel or hov_col else base)
                c.create_rectangle(cx - col_w / 2, ya + gap, cx + col_w / 2, yb - gap, outline="", fill=fill)
                self.segs.append((cx - col_w / 2, ya, cx + col_w / 2, yb, ci, comp, j))
            if self.metric == "total":
                total_txt = self._fmt_axis(comp["total"]) if comp.get("total") else "—"
            else:
                total_txt = str(comp["jobs"])
            c.create_text(cx, yv(acc) - 4, text=total_txt, anchor="s", fill=TEXT if not dim else MUTED,
                          font=self.bold if sel or hov_col else self.body)
            # company card
            ky0, ky1 = bottom + SP3, bottom + SP3 + card_h
            kx0, kx1 = cx - card_w / 2, cx + card_w / 2
            self._round_rect(c, kx0, ky0, kx1, ky1, min(8, card_h / 4),
                             fill=CARD_HOVER if hov_col and not sel else CARD,
                             outline=BLUE_HI if sel else "", width=3 if sel else 0)
            pad_x, pad_y = max(SP1 + 1, card_w * 0.05), max(SP1 + 1, card_h * 0.14)
            lg = self._card_logo(comp.get("afm"), card_w - 2 * pad_x, card_h - 2 * pad_y)
            if lg:
                c.create_image(cx, (ky0 + ky1) / 2, image=lg, anchor="center")
            else:
                c.create_text(cx, (ky0 + ky1) / 2, text=self._two_lines(short_name(comp["name"]), card_w - 2 * SP1 - 2),
                              fill=CARD_INK, font=self.card_font, justify="center", anchor="center")
            self.cols.append((x0 + slot * ci, x0 + slot * (ci + 1), ci, comp))
        c.create_line(x0, bottom, x1, bottom, fill=MUTED)
        if self.hover is not None:
            self._tooltip()

    def _fmt_axis(self, v: float) -> str:
        if self.metric == "jobs":
            return f"{v:g}"
        return f"{v / 1e6:.1f}M €".replace(".", ",") if v >= 1e6 else f"{v / 1e3:.0f}k €" if v >= 1e3 else f"{v:.0f} €"

    def _tooltip(self) -> None:
        c = self.canvas
        ci, ada = self.hover
        col = next((x for x in self.cols if x[2] == ci), None)
        if not col:
            return
        comp = col[3]
        seg = next((s for s in self.segs if s[4] == ci and s[6].get("ada") == ada), None)
        summary = f"Σύνολο: {money(comp.get('total'))} από {comp.get('jobs')} δουλειές · {comp.get('buyers')} φορείς"
        if seg:
            j = seg[6]
            d = parse_dt(j.get("date"))
            subj = j.get("subject", "")
            subj = subj if len(subj) <= 90 else subj[:89] + "…"
            lines = [comp["name"], "", f"Δουλειά: {subj}", f"{j.get('org', '')} · {d:%d/%m/%Y}" if d else j.get("org", ""),
                     f"Ποσό: {money(j.get('amount'))}", "", summary]
        else:
            lines = [comp["name"], f"ΑΦΜ: {comp.get('afm') or '—'}", summary]
        tid = c.create_text(0, 0, text="\n".join(lines), anchor="nw", fill=TEXT, font=self.body, tags="tip")
        bx0, by0, bx1, by1 = c.bbox(tid)
        w, h = bx1 - bx0 + 22, by1 - by0 + 16
        vx0 = c.canvasx(0)  # left edge of the visible (scrolled) part, in canvas coordinates
        x = self._mx + 18 if self._mx + 18 + w < vx0 + c.winfo_width() - 6 else self._mx - w - 18
        x = max(x, vx0 + 6)
        y = min(max(self._my - h // 2, 6), c.winfo_height() - h - 6)
        c.coords(tid, x + 11, y + 8)
        rid = c.create_rectangle(x, y, x + w, y + h, fill=RAISED, outline=LINE, tags="tip")
        c.tag_raise(tid, rid)

    def _hit(self, x: float, y: float):
        seg = next((s for s in self.segs if s[0] <= x <= s[2] and s[1] <= y <= s[3]), None)
        if seg:
            return (seg[4], seg[6].get("ada"))
        col = next((cl for cl in self.cols if cl[0] <= x < cl[1]), None)
        return (col[2], None) if col else None

    def on_motion(self, e) -> None:
        self._mx, self._my = self.canvas.canvasx(e.x), e.y  # canvas coords (the chart scrolls sideways)
        self.set_hover(self._hit(self._mx, self._my))

    def _xview(self, *args) -> None:
        self.canvas.xview(*args)
        if self.hover is not None:  # tooltip would be left behind at the old spot
            self.set_hover(None)

    def _on_wheel(self, e) -> str:
        self._xview("scroll", -3 if e.delta > 0 else 3, "units")
        return "break"

    def set_hover(self, h) -> None:
        same = h is not None and h == self.hover
        self.hover = h
        if same:  # same column/job under the mouse: move the tooltip only, no full redraw
            self.canvas.delete("tip")
            self._tooltip()
        else:
            self.draw()

    def on_click(self, e) -> None:
        h = self._hit(self.canvas.canvasx(e.x), e.y)
        if h is not None:
            comp = next(cl[3] for cl in self.cols if cl[2] == h[0])
            k = self.key_of(comp)
            self.select(None if k == self.selected else k)

    def select(self, key: str | None) -> None:
        self.selected = key
        if key:
            self.clear_btn.pack(side="left", padx=(SP2, 0))
        else:
            self.clear_btn.pack_forget()
        self.draw()
        self.fill_jobs()

    # -- jobs table --------------------------------------------------------------
    JOB_SHARE = {"company": 0.20, "subject": 0.54, "org": 0.26}  # how the free width is split

    def _size_job_columns(self, width: int) -> None:
        fixed = self._job_min_w["date"] + self._job_min_w["amount"]
        free = max(0, width - fixed - 4)
        for cid, share in self.JOB_SHARE.items():
            self.tree.column(cid, width=max(int(free * share), min(self._job_min_w[cid], 120)))

    @staticmethod
    def _clean_subject(s: str) -> str:
        """Subject without the «…» / "…" / (…) that often wraps the whole text."""
        s = " ".join((s or "").split())
        for a, b in (("«", "»"), ("“", "”"), ('"', '"'), ("(", ")")):
            if len(s) > 2 and s.startswith(a) and s.endswith(b) and s.count(a) == 1:
                s = s[1:-1].strip()
        return s

    def sort_jobs(self, col: str) -> None:
        cur, rev = self.job_sort
        self.job_sort = (col, (not rev) if cur == col else col in ("date", "amount"))
        self.fill_jobs()

    def fill_jobs(self) -> None:
        jobs = self.data.get("awards", [])
        if self.selected:
            jobs = [j for j in jobs if (j.get("afm") or j.get("company")) == self.selected]
        q = self.q.get().strip().lower()
        if q:
            jobs = [j for j in jobs if q in " ".join(str(j.get(f, "")) for f in ("company", "subject", "org", "afm")).lower()]
        col, rev = self.job_sort
        jobs = sorted(jobs, key=lambda j: (j.get(col) or 0) if col == "amount" else str(j.get(col) or "").lower(),
                      reverse=rev)
        self.tree.delete(*self.tree.get_children())
        self._jobs = {}
        for i, j in enumerate(jobs):
            iid = f"{j['ada']}#{i}"
            self._jobs[iid] = j
            d = parse_dt(j.get("date"))
            self.tree.insert("", "end", iid=iid, tags=("odd",) if i % 2 else (),
                             values=(d.strftime("%d/%m/%Y") if d else "", short_name(j.get("company", "")),
                                     self._clean_subject(j.get("subject", "")), j.get("org", ""), money(j.get("amount"))))
        if jobs:
            self.jobs_empty.place_forget()
        else:
            raw_q = self.q.get().strip()
            self.jobs_empty.configure(text=(
                f"Καμία δουλειά για «{raw_q}».\nΔοκίμασε άλλο όνομα εταιρείας, ΑΦΜ ή φορέα." if raw_q else
                "Φόρτωση δεδομένων από Διαύγεια…" if getattr(self, "_loading", False) else
                "Δεν υπάρχουν δεδομένα ακόμη.\nΠάτα «Ανανέωση» για νέα προσπάθεια."))
            off = self.app.row_height + SP2
            self.jobs_empty.place(relx=0, rely=0, relwidth=1, relheight=1, y=off, height=-off)
        total = sum(j.get("amount") or 0 for j in jobs)
        if self.selected:
            comp = next((c for c in self.data.get("companies", []) if self.key_of(c) == self.selected), {})
            lg = self.logo(comp.get("afm"), 28)
            if lg:
                self.title_logo.configure(image=lg)
                self.title_logo.pack(side="left", padx=(0, SP3), before=self.jobs_title)
            else:
                self.title_logo.pack_forget()
            self.jobs_title.configure(text=f"{short_name(comp.get('name', ''))}  ·  {len(jobs)} δουλειές · "
                                           f"σύνολο {money(total)}")
        else:
            self.title_logo.pack_forget()
            self.jobs_title.configure(text=f"Όλες οι δουλειές οθονών LED  ·  {len(jobs)} δουλειές · "
                                           f"σύνολο {money(total)}")

    def show_job(self) -> None:
        sel = self.tree.selection()
        j = self._jobs.get(sel[0]) if sel else None
        if j:
            self.job_detail.configure(fg=TEXT, text=f"{j['subject']}\n{j['company']} (ΑΦΜ {j.get('afm') or '—'}) · "
                                                     f"{j['org']} · {j.get('type', '')} · {money(j.get('amount'))}")

    def open_job(self) -> None:
        sel = self.tree.selection()
        j = self._jobs.get(sel[0]) if sel else None
        if j:
            webbrowser.open(j["url"])


def show_splash(root: tk.Tk) -> tk.Toplevel:
    sp = tk.Toplevel(root)
    sp.overrideredirect(True)
    sp.configure(background=BG, highlightthickness=1, highlightbackground=LINE)
    img = load_image("ledit_radar_splash.png")
    if img:
        lbl = tk.Label(sp, image=img, background=BG)
        lbl.image = img
        lbl.pack(padx=SP12, pady=(SP12, SP3))
    else:
        tk.Label(sp, text="LEDit", font=(FONT, FS_SPLASH, "bold"), fg=TEXT, bg=BG).pack(padx=SP12, pady=(SP12, SP2))
    tk.Label(sp, text=APP_NAME, font=(FONT, FS_TITLE, "bold"), fg=TEXT, bg=BG).pack()
    tk.Label(sp, text="Διαγωνισμοί δημοσίου για οθόνες LED", font=(FONT, FS_BODY), fg=MUTED, bg=BG).pack(pady=(SP1, 0))
    tk.Label(sp, text="Φόρτωση…", font=(FONT, FS_CAPTION), fg=BLUE_HI, bg=BG).pack(pady=(SP4, SP12))
    sp.update_idletasks()
    w, h = sp.winfo_reqwidth(), sp.winfo_reqheight()
    x = (sp.winfo_screenwidth() - w) // 2
    y = (sp.winfo_screenheight() - h) // 3
    sp.geometry(f"{w}x{h}+{x}+{y}")
    sp.lift()
    sp.attributes("-topmost", True)
    return sp


def main() -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LEDit.Radar")
        except Exception:
            pass
    root = tk.Tk()
    root.withdraw()
    splash = show_splash(root)
    App(root)

    def reveal():
        splash.destroy()
        root.deiconify()
        dark_title_bar(root)

    root.after(SPLASH_MS, reveal)
    root.mainloop()


if __name__ == "__main__":
    main()
