"""
LED Radar - desktop app for the sales team.

Shows the open Greek public tenders for LED displays (screens, video walls, LED signs,
scoreboards...) from the feed that GitHub Actions publishes every 3 hours.

  * New tenders are highlighted and announced with a Windows notification.
  * Double-click (or Enter) opens the tender PDF.
  * Each salesman's "seen" list is kept on their own PC (%APPDATA%\\LEDRadar).

Run:    python desktop_app.py
Build:  build_desktop.bat   ->  dist\\LED Radar.exe   (give this .exe to the salesmen)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import tkinter as tk
import urllib.request
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

# ---- Set this once, before building the .exe (your GitHub Pages address) -------------------
DEFAULT_FEED_URL = "https://ledit-ltd.github.io/led-radar/tenders.json"
# ------------------------------------------------------------------------------------------

APP_NAME = "LED Radar"
REFRESH_MINUTES = 30
NEW_FOR_FIRST_RUN_HOURS = 48
DATA_DIR = Path(os.environ.get("APPDATA", Path.home())) / "LEDRadar"
CONFIG_FILE = DATA_DIR / "config.json"
SEEN_FILE = DATA_DIR / "seen.json"
NOTIFIED_FILE = DATA_DIR / "notified.json"
CACHE_FILE = DATA_DIR / "last_feed.json"
LOCAL_FEED = Path(__file__).resolve().parent / "docs" / "tenders.json"  # for testing before GitHub


# ------------------------------------------------------------------ storage

def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def save_json(path: Path, value) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def feed_url() -> str:
    url = load_json(CONFIG_FILE, {}).get("feed_url") or DEFAULT_FEED_URL
    if os.environ.get("LED_RADAR_LOCAL") and LOCAL_FEED.exists():  # testing without GitHub
        return LOCAL_FEED.as_uri()
    return url


def fetch_feed(url: str) -> dict:
    if url.startswith("file:"):
        with urllib.request.urlopen(url) as r:
            return json.loads(r.read().decode("utf-8"))
    req = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}/1.0", "Cache-Control": "no-cache"})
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


# ------------------------------------------------------------------ app

COLUMNS = [  # id, heading, width, anchor
    ("new", "", 46, "center"),
    ("deadline", "Λήξη", 120, "w"),
    ("days", "Μέρες", 60, "e"),
    ("title", "Τίτλος", 520, "w"),
    ("authority", "Φορέας", 240, "w"),
    ("region", "Περιοχή", 170, "w"),
    ("budget", "Προϋπ. (χ. ΦΠΑ)", 120, "e"),
    ("source", "Πηγή", 70, "center"),
]


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.items: list[dict] = []
        self.seen: set[str] = set(load_json(SEEN_FILE, []))
        self.notified: set[str] = set(load_json(NOTIFIED_FILE, []))
        self.first_run = not SEEN_FILE.exists()
        self.sort_key, self.sort_rev = "deadline", False
        self.updated = ""

        root.title(APP_NAME)
        root.geometry("1280x720")
        root.minsize(820, 480)
        self._style()
        self._build()
        cached = load_json(CACHE_FILE, None)
        if cached:
            self._apply(cached, from_cache=True)
        self.refresh()

    # -- UI ----------------------------------------------------------------
    def _style(self) -> None:
        s = ttk.Style(self.root)
        if "vista" in s.theme_names():
            s.theme_use("vista")
        s.configure("Treeview", rowheight=26, font=("Segoe UI", 10))
        s.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))
        s.configure("Title.TLabel", font=("Segoe UI", 15, "bold"))
        s.configure("Muted.TLabel", foreground="#666")

    def _build(self) -> None:
        top = ttk.Frame(self.root, padding=(12, 10, 12, 6))
        top.pack(fill="x")
        ttk.Label(top, text="LED Radar · διαγωνισμοί οθονών LED", style="Title.TLabel").pack(side="left")
        ttk.Button(top, text="⚙", width=3, command=self.settings).pack(side="right")
        ttk.Button(top, text="Όλα διαβάστηκαν", command=self.mark_all_seen).pack(side="right", padx=4)
        ttk.Button(top, text="⟳ Ανανέωση", command=self.refresh).pack(side="right", padx=4)

        bar = ttk.Frame(self.root, padding=(12, 0, 12, 6))
        bar.pack(fill="x")
        ttk.Label(bar, text="Αναζήτηση:").pack(side="left")
        self.q = tk.StringVar()
        self.q.trace_add("write", lambda *_: self.render())
        ent = ttk.Entry(bar, textvariable=self.q, width=40)
        ent.pack(side="left", padx=(6, 14))
        self.only_new = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Μόνο νέα", variable=self.only_new, command=self.render).pack(side="left")
        self.status = ttk.Label(bar, text="Φόρτωση…", style="Muted.TLabel")
        self.status.pack(side="right")

        mid = ttk.Frame(self.root, padding=(12, 0, 12, 0))
        mid.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(mid, columns=[c[0] for c in COLUMNS], show="headings", selectmode="browse")
        for cid, head, width, anchor in COLUMNS:
            self.tree.heading(cid, text=head, command=lambda c=cid: self.sort_by(c))
            self.tree.column(cid, width=width, anchor=anchor, stretch=cid in ("title", "authority"))
        vs = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vs.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        self.tree.tag_configure("new", background="#fff4cc", font=("Segoe UI", 10, "bold"))
        self.tree.tag_configure("urgent", foreground="#b42318")
        self.tree.bind("<Double-1>", lambda e: self.open_selected())
        self.tree.bind("<Return>", lambda e: self.open_selected())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.show_detail())

        det = ttk.Frame(self.root, padding=(12, 8, 12, 12))
        det.pack(fill="x")
        self.detail = tk.Text(det, height=4, wrap="word", font=("Segoe UI", 10), relief="flat",
                              background=self.root.cget("background"))
        self.detail.pack(side="left", fill="x", expand=True)
        self.detail.configure(state="disabled")
        btns = ttk.Frame(det)
        btns.pack(side="right", padx=(10, 0))
        ttk.Button(btns, text="Άνοιγμα διακήρυξης", command=self.open_selected).pack(fill="x")
        ttk.Button(btns, text="Αντιγραφή link", command=self.copy_link).pack(fill="x", pady=4)

    # -- data --------------------------------------------------------------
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
        self.root.after(REFRESH_MINUTES * 60_000, self._scheduled)

    def _scheduled(self) -> None:
        self.refresh()

    def _apply(self, data: dict, from_cache: bool = False) -> None:
        self.items = data.get("tenders", [])
        self.updated = data.get("updated", "")
        if not from_cache:
            save_json(CACHE_FILE, data)
        if self.first_run and self.items:
            # First launch: only the last 48h count as new, the rest are marked as seen.
            cutoff = datetime.now() - timedelta(hours=NEW_FOR_FIRST_RUN_HOURS)
            for it in self.items:
                fs = parse_dt(it.get("first_seen"))
                if not fs or fs < cutoff:
                    self.seen.add(it["id"])
            self.first_run = False
            save_json(SEEN_FILE, sorted(self.seen))

        fresh = [it for it in self.items if it["id"] not in self.seen and it["id"] not in self.notified]
        if fresh and not from_cache:
            top = fresh[0]
            notify(f"{len(fresh)} νέοι διαγωνισμοί οθονών LED", f"{top['title'][:110]} — {top['authority'][:50]}")
            self.notified |= {it["id"] for it in fresh}
            save_json(NOTIFIED_FILE, sorted(self.notified))
        self.render()

    # -- table ---------------------------------------------------------------
    def sort_by(self, key: str) -> None:
        self.sort_rev = (not self.sort_rev) if self.sort_key == key else key in ("budget", "new")
        self.sort_key = key
        self.render()

    def _sort_value(self, it: dict):
        k = self.sort_key
        if k in ("deadline", "days"):
            return it.get("deadline") or "9999"
        if k == "budget":
            return it.get("budget") or 0
        if k == "new":
            return it["id"] not in self.seen
        return (it.get(k) or "").lower()

    def render(self) -> None:
        q = self.q.get().strip().lower()
        rows = [it for it in self.items
                if (not q or q in " ".join(str(it.get(f, "")) for f in ("title", "authority", "region", "ref")).lower())
                and (not self.only_new.get() or it["id"] not in self.seen)]
        rows.sort(key=self._sort_value, reverse=self.sort_rev)
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        today = datetime.now().date()
        for it in rows:
            dl = parse_dt(it.get("deadline"))
            days = (dl.date() - today).days if dl else None
            tags = []
            if it["id"] not in self.seen:
                tags.append("new")
            if days is not None and days <= 3:
                tags.append("urgent")
            self.tree.insert("", "end", iid=it["id"], tags=tags, values=(
                "ΝΕΟ" if "new" in tags else "",
                dl.strftime("%d/%m/%Y %H:%M") if dl else "—",
                "" if days is None else days,
                it.get("title", ""), it.get("authority", ""), it.get("region", ""),
                money(it.get("budget")), it.get("source", ""),
            ))
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])
        new_count = sum(1 for it in self.items if it["id"] not in self.seen)
        upd = parse_dt(self.updated)
        feed_time = upd.strftime('%d/%m %H:%M') if upd else '—'
        if not self.items:
            self.status.configure(text=f"Κανένας ανοιχτός διαγωνισμός οθονών LED αυτή τη στιγμή · έλεγχος {feed_time}")
        else:
            self.status.configure(text=f"{len(self.items)} ανοιχτοί · {new_count} νέοι · feed {feed_time}")

    def _selected(self) -> dict | None:
        sel = self.tree.selection()
        return next((it for it in self.items if sel and it["id"] == sel[0]), None)

    def show_detail(self) -> None:
        it = self._selected()
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        if it:
            self.detail.insert("end", it["title"] + "\n")
            self.detail.insert("end", f"{it['authority']} · {it.get('region') or ''}\n")
            self.detail.insert("end", f"{it.get('procedure') or ''} · {it['source']} {it['ref']} · "
                                      f"Προϋπ.: {money(it.get('budget'))}\n{it['url']}")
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
        self.mark_seen(it["id"] for it in self.items)

    def settings(self) -> None:
        cur = feed_url()
        url = simpledialog.askstring(APP_NAME, "Διεύθυνση feed (tenders.json):", initialvalue=cur, parent=self.root)
        if url and url != cur:
            cfg = load_json(CONFIG_FILE, {})
            cfg["feed_url"] = url.strip()
            save_json(CONFIG_FILE, cfg)
            messagebox.showinfo(APP_NAME, "Αποθηκεύτηκε. Γίνεται ανανέωση.")
            self.refresh()


def main() -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
