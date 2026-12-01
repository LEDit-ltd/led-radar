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
BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))  # PyInstaller-aware
ASSETS = BASE_DIR / "assets"
LOCAL_FEED = Path(__file__).resolve().parent / "docs" / "tenders.json"

# Black theme, LEDit blue from the logo
BG = "#000000"
PANEL = "#0e0e0e"
RAISED = "#1a1a1a"
LINE = "#2a2a2a"
TEXT = "#f2f2f2"
MUTED = "#9a9a9a"
BLUE = "#2e5090"
BLUE_HI = "#4a74c9"
NEW_BG = "#12264a"
RED = "#ff6b6b"
FONT = "Segoe UI"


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


# ------------------------------------------------------------------ helpers

def parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def money(v) -> str:
    return f"{v:,.0f} €".replace(",", ".") if v else "—"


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


# ------------------------------------------------------------------ app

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
        self.sort = {"open": ("deadline", False), "recent": ("deadline", True)}
        self.updated = ""
        self.images = {k: load_image(f) for k, f in
                       (("header", "ledit_logo_header.png"), ("splash", "ledit_logo.png"), ("icon", "ledit_icon.png"))}

        root.title(APP_NAME)
        root.configure(background=BG)
        # Column widths measured with the real fonts, so they fit at any Windows display scaling.
        body, bold = tkfont.Font(family=FONT, size=10), tkfont.Font(family=FONT, size=10, weight="bold")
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
        if self.images["icon"]:
            root.iconphoto(True, self.images["icon"])
        if (ASSETS / "ledit.ico").exists():
            try:
                root.iconbitmap(default=str(ASSETS / "ledit.ico"))
            except Exception:
                pass
        self._style()
        self._build()
        dark_title_bar(root)

        cached = load_json(CACHE_FILE, None)
        if cached:
            self._apply(cached, from_cache=True)
        self.refresh()

    # -- theme ---------------------------------------------------------------
    def _style(self) -> None:
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=TEXT, fieldbackground=PANEL, bordercolor=LINE,
                    lightcolor=LINE, darkcolor=LINE, troughcolor=PANEL, focuscolor=BLUE, font=(FONT, 10))
        s.configure("TFrame", background=BG)
        s.configure("TLabel", background=BG, foreground=TEXT)
        s.configure("Muted.TLabel", background=BG, foreground=MUTED)
        s.configure("Radar.TLabel", background=BG, foreground=TEXT, font=(FONT, 18, "bold"))
        s.configure("Empty.TLabel", background=PANEL, foreground=MUTED, font=(FONT, 12))
        s.configure("TButton", background=RAISED, foreground=TEXT, bordercolor=LINE, padding=(12, 6))
        s.map("TButton", background=[("active", BLUE), ("pressed", BLUE_HI)])
        s.configure("Accent.TButton", background=BLUE, foreground="#ffffff", bordercolor=BLUE)
        s.map("Accent.TButton", background=[("active", BLUE_HI)])
        s.configure("TEntry", fieldbackground=RAISED, foreground=TEXT, insertcolor=TEXT, bordercolor=LINE, padding=5)
        s.configure("TCheckbutton", background=BG, foreground=TEXT, indicatorbackground=RAISED,
                    indicatorforeground=TEXT)
        s.map("TCheckbutton", background=[("active", BG)], indicatorbackground=[("selected", BLUE)])
        s.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 4, 0, 0))
        s.configure("TNotebook.Tab", background=RAISED, foreground=MUTED, padding=(16, 7), bordercolor=LINE,
                    font=(FONT, 10, "bold"))
        s.map("TNotebook.Tab", background=[("selected", BLUE)], foreground=[("selected", "#ffffff")])
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT,
                    rowheight=self.row_height,
                    bordercolor=LINE, font=(FONT, 10))
        s.map("Treeview", background=[("selected", BLUE)], foreground=[("selected", "#ffffff")])
        s.configure("Treeview.Heading", background=RAISED, foreground=MUTED, bordercolor=LINE, relief="flat",
                    font=(FONT, 10, "bold"), padding=(6, 6))
        s.map("Treeview.Heading", background=[("active", LINE)])
        s.configure("Vertical.TScrollbar", background=RAISED, troughcolor=PANEL, bordercolor=PANEL,
                    arrowcolor=MUTED)

    # -- layout --------------------------------------------------------------
    def _build(self) -> None:
        top = ttk.Frame(self.root, padding=(16, 14, 16, 8))
        top.pack(fill="x")
        if self.images["header"]:
            ttk.Label(top, image=self.images["header"]).pack(side="left")
            ttk.Label(top, text="Radar", style="Radar.TLabel").pack(side="left", padx=(10, 0))
        else:
            ttk.Label(top, text=APP_NAME, style="Radar.TLabel").pack(side="left")
        ttk.Label(top, text="   Διαγωνισμοί δημοσίου για οθόνες LED", style="Muted.TLabel").pack(side="left", pady=(6, 0))
        ttk.Button(top, text="⚙", width=3, command=self.settings).pack(side="right")
        ttk.Button(top, text="Όλα διαβάστηκαν", command=self.mark_all_seen).pack(side="right", padx=6)
        ttk.Button(top, text="⟳  Ανανέωση", style="Accent.TButton", command=self.refresh).pack(side="right")

        bar = ttk.Frame(self.root, padding=(16, 0, 16, 8))
        bar.pack(fill="x")
        ttk.Label(bar, text="Αναζήτηση").pack(side="left")
        self.q = tk.StringVar()
        self.q.trace_add("write", lambda *_: self.render())
        ttk.Entry(bar, textvariable=self.q, width=42).pack(side="left", padx=(8, 16))
        self.only_new = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Μόνο νέα", variable=self.only_new, command=self.render).pack(side="left")
        self.status = ttk.Label(bar, text="Φόρτωση…", style="Muted.TLabel")
        self.status.pack(side="right")

        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=16)
        self.trees: dict[str, ttk.Treeview] = {}
        self.empty: dict[str, ttk.Label] = {}
        for key in ("open", "recent"):
            frame = ttk.Frame(self.nb)
            self.nb.add(frame, text="")
            tree = ttk.Treeview(frame, columns=[c[0] for c in COLUMNS], show="headings", selectmode="browse")
            for cid, head, width, anchor in COLUMNS:
                tree.heading(cid, text=head, command=lambda c=cid, k=key: self.sort_by(k, c))
                w = self.col_widths[cid]
                tree.column(cid, width=w, minwidth=min(w, self.col_widths["new"]),
                            anchor=anchor, stretch=cid in ("title", "authority"))
            if key == "recent":
                tree.configure(displaycolumns=[c[0] for c in COLUMNS if c[0] != "new"])
            vs = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=vs.set)
            tree.pack(side="left", fill="both", expand=True)
            vs.pack(side="right", fill="y")
            tree.tag_configure("new", background=NEW_BG, foreground="#ffffff", font=(FONT, 10, "bold"))
            tree.tag_configure("urgent", foreground=RED)
            tree.tag_configure("closed", foreground=MUTED)
            tree.bind("<Double-1>", lambda e: self.open_selected())
            tree.bind("<Return>", lambda e: self.open_selected())
            tree.bind("<<TreeviewSelect>>", lambda e: self.show_detail())
            self.trees[key] = tree
            self.empty[key] = ttk.Label(frame, style="Empty.TLabel", anchor="center", justify="center")
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.show_detail())

        det = ttk.Frame(self.root, padding=(16, 10, 16, 14))
        det.pack(fill="x")
        self.detail = tk.Text(det, height=4, wrap="word", font=(FONT, 10), relief="flat", background=PANEL,
                              foreground=TEXT, insertbackground=TEXT, highlightthickness=1,
                              highlightbackground=LINE, padx=10, pady=8)
        self.detail.pack(side="left", fill="x", expand=True)
        self.detail.configure(state="disabled")
        btns = ttk.Frame(det)
        btns.pack(side="right", padx=(12, 0))
        ttk.Button(btns, text="Άνοιγμα διακήρυξης", style="Accent.TButton", command=self.open_selected).pack(fill="x")
        ttk.Button(btns, text="Αντιγραφή link", command=self.copy_link).pack(fill="x", pady=6)

    # -- data ----------------------------------------------------------------
    def refresh(self) -> None:
        self.status.configure(text="Ενημέρωση…")
        url = feed_url()

        def work():
            try:
                data = fetch_feed(url)
                self.root.after(0, lambda: self._apply(data))
            except Exception as e:
                self.root.after(0, lambda: self.status.configure(text=f"Σφάλμα σύνδεσης: {e}"))

        threading.Thread(target=work, daemon=True).start()
        if getattr(self, "_timer", None):
            self.root.after_cancel(self._timer)
        self._timer = self.root.after(REFRESH_MINUTES * 60_000, self.refresh)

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
            notify(f"{len(fresh)} νέοι διαγωνισμοί οθονών LED", f"{top['title'][:110]} — {top['authority'][:50]}")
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
        if key == "open" and self.only_new.get():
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
        n_open = self._fill("open", self.open_items)
        n_recent = self._fill("recent", self.recent_items)
        new_count = sum(1 for it in self.open_items if it["id"] not in self.seen)
        self.nb.tab(0, text=f"  Ανοιχτοί ({len(self.open_items)})  " + (f"• {new_count} νέοι  " if new_count else ""))
        self.nb.tab(1, text=f"  Έληξαν πρόσφατα ({len(self.recent_items)})  ")

        msgs = {
            "open": ("Κανένας ανοιχτός διαγωνισμός για οθόνες LED αυτή τη στιγμή.\n"
                     "Η λίστα ελέγχεται αυτόματα κάθε 3 ώρες — θα ειδοποιηθείς μόλις βγει νέος.\n\n"
                     "Δες την καρτέλα «Έληξαν πρόσφατα» για τους διαγωνισμούς των τελευταίων μηνών."),
            "recent": "Δεν υπάρχουν διαγωνισμοί που έληξαν πρόσφατα.",
        }
        for key, n in (("open", n_open), ("recent", n_recent)):
            lbl = self.empty[key]
            if n == 0:
                lbl.configure(text=msgs[key] if not self.q.get().strip() else "Κανένα αποτέλεσμα για την αναζήτηση.")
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
        self.status.configure(text=f"Τελευταίος έλεγχος: {upd.strftime('%d/%m %H:%M') if upd else '—'}")

    def _current(self) -> tuple[str, ttk.Treeview]:
        key = "open" if self.nb.index(self.nb.select()) == 0 else "recent"
        return key, self.trees[key]

    def _selected(self) -> dict | None:
        key, tree = self._current()
        sel = tree.selection()
        items = self.open_items if key == "open" else self.recent_items
        return next((it for it in items if sel and it["id"] == sel[0]), None)

    def show_detail(self) -> None:
        it = self._selected()
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        if it:
            self.detail.insert("end", it["title"] + "\n")
            self.detail.insert("end", f"{it['authority']} · {it.get('region') or ''}\n")
            self.detail.insert("end", f"{it.get('procedure') or ''} · {it['source']} {it['ref']} · "
                                      f"Προϋπ.: {money(it.get('budget'))}\n{it['url']}")
        else:
            self.detail.insert("end", "Επίλεξε έναν διαγωνισμό για λεπτομέρειες · διπλό κλικ ανοίγει τη διακήρυξη.")
        self.detail.configure(state="disabled")

    def mark_seen(self, ids) -> None:
        self.seen |= set(ids)
        save_json(SEEN_FILE, sorted(self.seen))
        self.render()

    def open_selected(self) -> None:
        it = self._selected()
        if it:
            webbrowser.open(it["url"])
            self.mark_seen([it["id"]])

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


def show_splash(root: tk.Tk) -> tk.Toplevel:
    sp = tk.Toplevel(root)
    sp.overrideredirect(True)
    sp.configure(background=BG, highlightthickness=1, highlightbackground=LINE)
    img = load_image("ledit_logo.png")
    if img:
        lbl = tk.Label(sp, image=img, background=BG)
        lbl.image = img
        lbl.pack(padx=60, pady=(46, 8))
    else:
        tk.Label(sp, text="LEDit", font=(FONT, 34, "bold"), fg=TEXT, bg=BG).pack(padx=60, pady=(46, 8))
    tk.Label(sp, text="Radar", font=(FONT, 20, "bold"), fg=TEXT, bg=BG).pack()
    tk.Label(sp, text="Διαγωνισμοί δημοσίου για οθόνες LED", font=(FONT, 10), fg=MUTED, bg=BG).pack(pady=(4, 0))
    tk.Label(sp, text="Φόρτωση…", font=(FONT, 9), fg=BLUE_HI, bg=BG).pack(pady=(18, 36))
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
