"""
LED Display Radar - finds Greek public-sector tenders (διαγωνισμούς) for LED displays:
LED screens / video walls, γιγαντοοθόνες, LED signs & επιγραφές, variable-message signs,
scoreboards, passenger-information displays, and professional sports timing systems
(χρονομέτρηση, shot clocks, photo finish - Stramatel-type). Lighting fixtures (φωτιστικά, λαμπτήρες,
οδοφωτισμός, Christmas lights) are filtered out.

Sources
  * ΚΗΜΔΗΣ (cerpp.eprocurement.gov.gr) - every Greek public procurement notice,
    including small direct awards / "Προσκλήσεις".
  * TED (ted.europa.eu) - the big, above-EU-threshold Greek tenders.

What it does
  * Searches both sources by keyword (LED, οθόνη, video wall, πινακίδα, επιγραφή...) and display CPV codes.
  * Scores each notice for LED-display relevance and drops lighting, PC monitors and false hits.
  * By default shows only tenders still open (deadline not passed).
  * Remembers what you've already seen and flags NEW ones, with a Windows notification.
  * Writes an HTML report (led_tenders.html) and a CSV (led_tenders.csv).

Usage
  python main_app.py                 # search last 60 days, open tenders only
  python main_app.py --days 120      # look further back
  python main_app.py --all           # include tenders whose deadline has passed
  python main_app.py --min-budget 10000
  python main_app.py --watch 60      # re-check every 60 minutes, notify on new ones
  python main_app.py --no-ted        # ΚΗΜΔΗΣ only

Only the Python standard library is used - nothing to install.
"""

from __future__ import annotations

import argparse
import csv
import html
import http.client
import json
import re
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import webbrowser
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE_FILE = HERE / "led_tenders_seen.json"
HTML_FILE = HERE / "led_tenders.html"
CSV_FILE = HERE / "led_tenders.csv"

KIMDIS_URL = "https://cerpp.eprocurement.gov.gr/khmdhs-opendata/notice"
KIMDIS_PDF = "https://cerpp.eprocurement.gov.gr/khmdhs-opendata/notice/attachment/{ref}"
TED_URL = "https://api.ted.europa.eu/v3/notices/search"
USER_AGENT = "LED-Display-Radar/1.0 (+python urllib)"

# Title keywords sent to ΚΗΜΔΗΣ (substring search; the API ignores case and accents).
SEARCH_TERMS = ["LED", "οθον", "video wall", "videowall", "γιγαντοοθ", "επιγραφ", "πινακιδ",
                "μεταβλητ", "display", "πινακα αποτελεσμ", "πινακες αποτελεσμ", "επιβατων",
                # professional sports timing (Stramatel-type systems)
                "χρονομετρ", "timing", "scoreboard", "shot clock", "photo finish"]

# Display / signage CPV codes (ΚΗΜΔΗΣ requires the check digit: ########-#).
# These are broad (they also cover PC monitors and road signs); the scoring below filters.
DISPLAY_CPVS = {
    "32351200-0": "Οθόνες",
    "30231300-0": "Οθόνες προβολής",
    "30231310-3": "Επίπεδες οθόνες",
    "34992000-7": "Πινακίδες και φωτεινές πινακίδες",
    "34992100-8": "Φωτεινές πινακίδες κυκλοφορίας",
    "31523200-0": "Πινακίδες μόνιμων μηνυμάτων",
    "34996000-5": "Εξοπλισμός ελέγχου/σήμανσης οδών (VMS)",
    "32321200-1": "Οπτικοακουστικός εξοπλισμός",
    "32322000-6": "Εξοπλισμός πολυμέσων",
    "31712341-2": "Δίοδοι εκπομπής φωτός (LED)",
    # Sports: scoreboards / timing often hide inside "sports facility upgrade" tenders (only the item
    # descriptions say "ηλεκτρονικός πίνακας αποτελεσμάτων και χρονομέτρων"); the scoring reads those.
    "31711200-5": "Ηλεκτρονικοί πίνακες γηπέδων",
    "37415000-0": "Αθλητικός εξοπλισμός",
}


# --------------------------------------------------------------------------- utils

def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def norm(s: str) -> str:
    return strip_accents(s or "").lower()


LED_RE = re.compile(r"(?<![a-zα-ω])led(?![a-zα-ω])", re.IGNORECASE)

# Terms that are LED-display tenders on their own, even without the word "LED".
DISPLAY_STRONG = ["video wall", "videowall", "video-wall", "led wall", "ledwall", "γιγαντοοθον",
                  "μεταβλητων μηνυματων", "μεταβλητου μηνυματος", "μεταβλητης σημανσης", "vms",
                  "κυλιομεν", "scoreboard", "πινακα αποτελεσματ", "πινακες αποτελεσματ",
                  "πινακων αποτελεσματ", "ηλεκτρονικ πινακ", "ηλεκτρονικων πινακ", "ηλεκτρονικης πινακ",
                  "ηλεκτρονικων διαφημιστικων πινακ", "ψηφιακ πινακ", "ψηφιακων πινακ", "digital signage",
                  "ψηφιακη σημανση", "ψηφιακης σημανσης"]
# Display words that need a second hint (LED, ηλεκτρονικ/ψηφιακ/φωτειν...) to count.
DISPLAY_GENERIC = ["οθον", "display", "screen", "πινακιδ", "επιγραφ", "signage", "επιβατων"]
DISPLAY_HINTS = ["ηλεκτρονικ", "ψηφιακ", "φωτειν", "πληροφορησ", "ενημερωσ", "διαφημιστ", "εξωτερικ"]
# Professional sports timing systems (Stramatel-type: timing consoles, shot clocks, swimming / athletics timing).
TIMING_STRONG = ["συστημα χρονομετρησ", "συστηματος χρονομετρησ", "συστηματα χρονομετρησ", "συστηματων χρονομετρησ",
                 "timing system", "shot clock", "shotclock", "photo finish", "photofinish", "φωτοφινις",
                 "χρονομετρ 24", "24 δευτερολεπτ", "πλακες αφης", "touch pad", "touchpad"]
TIMING_GENERIC = ["χρονομετρ", "timing"]
# Shot clocks written as "χρονόμετρα 24΄΄/14΄΄", "24''/14''", "14/24", "24 δευτερολέπτων".
TIMING_SYSTEM_RE = re.compile(r"συστημ\w*\s+(?:\w+\s+)?χρονομετρ")  # "συστημάτων (ηλεκτρονικής) χρονομέτρησης"
SHOT_CLOCK_RE = re.compile(r"χρονομετρ\w*\s+24|24\s*[΄'\"″]{0,2}\s*/\s*14|14\s*[΄'\"″]{0,2}\s*/\s*24|24\s*δευτερολεπτ")
# We sell timing EQUIPMENT: chip-timing services for races/events are not our market.
# Judged on the TITLE only (descriptions mention "αθλητικές εγκαταστάσεις" etc.).
RACE_EVENT = ["run", "trail", "μαραθων", "δρομε", "δρομο", "δρομου", "ραλλ", "endurance", "μεταλλι", "τριαθλ",
              "αγωνων βουνου", "ορειν"]
SERVICE_WORDS = ["υπηρεσι", "ηπηρεσι", "παροχη", "συνδιοργανωσ", "δαπανες", "καλυψη χρονομετρ",
                 "χρονομετρηση αγων", "χρονομετρησης αγων", "χρονομετρηση αθλητ", "χρονομετρησης αθλητ"]
EQUIPMENT_WORDS = ["προμηθει", "προμ.", "τοποθετησ", "εγκατασταση", "εγκαταστασης", "επισκευ", "αναβαθμισ",
                   "συντηρησ"]
# Sports context that turns a plain "χρονόμετρο" into a sports-timing tender (not lab stopwatches).
# Matched at the start of a word only ("αγων" must not match "διαγωνισμός").
SPORT_RE = re.compile(r"(?<![a-zα-ω])(?:" + "|".join([
    "αγων", "αθλητ", "κολυμβ", "πισιν", "στιβ", "γηπεδ", "σταδιο", "σταδιου", "γυμναστηρ", "καλαθοσφαιρ",
    "πετοσφαιρ", "χειροσφαιρ", "ποδοσφαιρ", "υδατοσφαιρ", "μπασκετ", "βολει", "ποδηλατ", "μαραθων",
    "κλειστο γυμν", "κλειστου γυμν", "sport", "οακα"]) + ")")
# Lighting = what the user does NOT want.
LIGHTING = ["φωτιστικ", "λαμπτηρ", "λαμπες", "λαμπων", "οδοφωτισμ", "ηλεκτροφωτισμ", "φωτισμ",
            "προβολε", "ταινια led", "ταινιες led", "χριστουγενν", "εορταστικ", "φωτακ", "φωτοσωλην"]
# Not LED displays: PC monitors, TVs, interactive boards, projectors.
NOT_LED_DISPLAY = ["η/υ", "υπολογιστ", "τηλεορασ", "διαδραστικ", "οθονες αφης", "οθονη αφης",
                   "monitor", "laptop", "φορητ", "βιντεοπροβολ", "projector", "οθονη προβολης",
                   "οθονες προβολης", "οθονων προβολης"]


def relevance(title: str, descriptions: list[str], cpvs: list[str]) -> tuple[int, list[str]]:
    """Score 0..100 how likely a notice is an LED-display tender. Returns (score, reasons)."""
    text = " ".join(norm(" ".join([title, *descriptions])).split())
    led = bool(LED_RE.search(text))
    strong = [s for s in DISPLAY_STRONG if s in text]
    generic = [s for s in DISPLAY_GENERIC if s in text]
    hints = [s for s in DISPLAY_HINTS if s in text]
    lighting = any(s in text for s in LIGHTING)
    not_led = any(s in text for s in NOT_LED_DISPLAY)

    score, why = 0, []
    if strong:
        score, why = 80, ["οθόνη/πινακίδα LED"]
        if led:
            score = 100
    elif generic and led:
        score, why = 90, ["LED", "οθόνη/πινακίδα"]
    elif generic and hints:
        score, why = 55, ["ηλεκτρονική οθόνη/πινακίδα"]
    elif generic:
        score, why = 25, ["οθόνη/πινακίδα"]
    # "LED" on its own, without any display word, is almost always lighting -> 0.

    # Sports timing systems: a product term counts alone, a plain "χρονόμετρο" needs a sports context.
    shot_clock = bool(SHOT_CLOCK_RE.search(text)) or "shot clock" in text or "shotclock" in text
    timing_strong = any(s in text for s in TIMING_STRONG) or shot_clock or bool(TIMING_SYSTEM_RE.search(text))
    timing_generic = any(s in text for s in TIMING_GENERIC)
    sport = bool(SPORT_RE.search(text))
    t_title = " ".join(norm(title).split())
    race_service = (any(s in t_title for s in RACE_EVENT)
                    or (any(s in t_title for s in SERVICE_WORDS) and not any(s in t_title for s in EQUIPMENT_WORDS)))
    timing = 0
    if race_service:
        pass  # timing service for a race/event, not equipment
    elif timing_strong:
        timing = 95 if sport else 85
    elif timing_generic:
        timing = 85 if sport else 40  # e.g. stopwatches for school labs stay below the cut
    if timing > score:
        score, why = timing, ["shot clock" if shot_clock else "σύστημα χρονομέτρησης"] + (why if score >= 60 else [])
    elif timing >= 60:
        why.append("χρονομέτρηση")

    if score and lighting:
        score -= 30
        why.append("περιέχει και φωτισμό")
    if score and not_led and not strong and timing < 60:  # PC/TV deals often say "οθόνη LED" - not our market
        score = min(score, 20)
        why.append("μάλλον Η/Υ/TV/προβολή")
    return max(score, 0), why


def parse_dt(value) -> datetime | None:
    if not value:
        return None
    if isinstance(value, list):
        value = min((v for v in value if v), default=None)
        if not value:
            return None
    s = str(value).strip().replace("Z", "+00:00")
    for cut in (s, s[:19], s[:10]):
        try:
            dt = datetime.fromisoformat(cut)
            return dt.replace(tzinfo=None)
        except ValueError:
            continue
    return None


def http_json(url: str, body: dict | None = None, retries: int = 6) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if data is not None:
        headers["Content-Type"] = "application/json"
    delay = 5.0
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 502, 503, 504) and attempt < retries - 1:
                wait = float(e.headers.get("Retry-After") or delay)
                log(f"   ...server busy (HTTP {e.code}), waiting {wait:.0f}s")
                time.sleep(wait)
                delay = min(delay * 2, 120)
                continue
            detail = e.read()[:300].decode("utf-8", "replace")
            if e.code == 404 and "No notices found" in detail:  # ΚΗΜΔΗΣ: empty result
                return {"content": [], "last": True}
            raise RuntimeError(f"HTTP {e.code}: {detail}") from None
        except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError) as e:
            if attempt < retries - 1:
                log(f"   ...network error ({e}), retrying in {delay:.0f}s")
                time.sleep(delay)
                delay = min(delay * 2, 120)
                continue
            raise
    raise RuntimeError("unreachable")


def log(msg: str) -> None:
    print(msg, flush=True)


# --------------------------------------------------------------------------- model

@dataclass
class Tender:
    source: str
    ref: str
    title: str
    authority: str
    deadline: datetime | None
    published: datetime | None
    budget: float | None
    region: str
    procedure: str
    cpvs: list[str]
    url: str
    score: int = 0
    reasons: list[str] = field(default_factory=list)
    is_new: bool = False

    @property
    def is_open(self) -> bool:
        return self.deadline is None or self.deadline >= datetime.now()

    @property
    def days_left(self) -> int | None:
        if not self.deadline:
            return None
        return (self.deadline.date() - date.today()).days


# --------------------------------------------------------------------------- ΚΗΜΔΗΣ

KIMDIS_MAX_SPAN_DAYS = 90  # query in windows to keep each request light


def kimdis_query(body: dict, max_pages: int) -> list[dict]:
    out, page = [], 0
    while page < max_pages:
        d = http_json(f"{KIMDIS_URL}?page={page}", body)
        out.extend(d.get("content") or [])
        if d.get("last", True):
            break
        page += 1
        time.sleep(1.5)
    return out


def kimdis_to_tender(n: dict) -> Tender:
    objs = n.get("objectDetails") or []
    cpvs = [c.get("key", "") for o in objs for c in (o.get("cpvs") or [])]
    descs = [o.get("shortDescription") or "" for o in objs]
    region = ", ".join(filter(None, [(n.get("nutsCode") or {}).get("value"), n.get("nutsCity")]))
    ref = n.get("referenceNumber", "")
    t = Tender(
        source="ΚΗΜΔΗΣ",
        ref=ref,
        title=" ".join((n.get("title") or "").split()),
        authority=(n.get("organization") or {}).get("value", ""),
        deadline=parse_dt(n.get("finalSubmissionDate")),
        published=parse_dt(n.get("submissionDate") or n.get("signedDate")),
        budget=n.get("totalCostWithoutVAT"),
        region=region,
        procedure=" / ".join(filter(None, [(n.get("noticeType") or {}).get("value"),
                                           (n.get("typeOfProcedure") or {}).get("value")])),
        cpvs=cpvs,
        url=KIMDIS_PDF.format(ref=ref),
    )
    t.score, t.reasons = relevance(t.title, descs, cpvs)
    return t


def fetch_kimdis(days: int, open_only: bool, max_pages: int) -> list[Tender]:
    today = date.today()
    start = today - timedelta(days=days)
    windows = []
    s = start
    while s <= today:
        e = min(s + timedelta(days=KIMDIS_MAX_SPAN_DAYS - 1), today)
        windows.append((s, e))
        s = e + timedelta(days=1)

    queries = [{"title": t} for t in SEARCH_TERMS]
    queries += [{"cpvItems": list(DISPLAY_CPVS)}]

    raw: dict[str, dict] = {}
    for q in queries:
        label = q.get("title") or "CPV οθονών/πινακίδων"
        for ws, we in windows:
            body = dict(q, dateFrom=ws.isoformat(), dateTo=we.isoformat())
            if open_only:
                body["finalDateFrom"] = datetime.now().strftime("%Y-%m-%d 00:00")
            try:
                rows = kimdis_query(body, max_pages)
            except Exception as e:  # keep going with other queries
                log(f"   ! ΚΗΜΔΗΣ query '{label}' failed: {e}")
                continue
            for r in rows:
                raw[r.get("referenceNumber")] = r
            log(f"   ΚΗΜΔΗΣ '{label}' {ws}..{we}: {len(rows)} results")
            time.sleep(2)

    return [kimdis_to_tender(n) for n in raw.values() if not n.get("cancelled") and not n.get("revoked")]


# --------------------------------------------------------------------------- TED

def ted_text(v) -> str:
    if isinstance(v, dict):
        for lang in ("ell", "ELL", "eng", "ENG"):
            if v.get(lang):
                x = v[lang]
                return x[0] if isinstance(x, list) else x
        x = next(iter(v.values()), "")
        return x[0] if isinstance(x, list) else x
    if isinstance(v, list):
        return ted_text(v[0]) if v else ""
    return str(v or "")


def fetch_ted(days: int, open_only: bool) -> list[Tender]:
    since = (date.today() - timedelta(days=days)).strftime("%Y%m%d")
    cpvs = " ".join(c.split("-")[0] for c in DISPLAY_CPVS)
    query = (f"buyer-country=GRC AND publication-date>={since} AND "
             f"(classification-cpv IN ({cpvs}) OR notice-title~\"LED\" OR notice-title~\"οθόν*\" "
             f"OR notice-title~\"γιγαντοοθόν*\" OR notice-title~\"video wall\" OR notice-title~\"χρονομέτρ*\" "
             f"OR notice-title~\"timing\" OR notice-title~\"scoreboard\")")
    fields = ["publication-number", "notice-title", "buyer-name", "deadline-receipt-tender-date-lot",
              "publication-date", "classification-cpv", "notice-type", "estimated-value-glo",
              "estimated-value-lot", "place-of-performance", "description-lot", "links"]
    out, token = [], None
    for _ in range(10):
        body = {"query": query, "fields": fields, "limit": 100, "paginationMode": "ITERATION",
                "scope": "ACTIVE" if open_only else "ALL"}
        if token:
            body["iterationNextToken"] = token
        try:
            d = http_json(TED_URL, body)
        except Exception as e:
            log(f"   ! TED query failed: {e}")
            break
        for n in d.get("notices") or []:
            pub = n.get("publication-number", "")
            cpv_list = [str(c) for c in (n.get("classification-cpv") or [])]
            descs = [ted_text(n.get("description-lot"))]
            links = (n.get("links") or {}).get("html") or {}
            budget = n.get("estimated-value-glo") or n.get("estimated-value-lot")
            if isinstance(budget, list):
                budget = sum(float(b) for b in budget if b) or None
            t = Tender(
                source="TED",
                ref=pub,
                title=ted_text(n.get("notice-title")),
                authority=ted_text(n.get("buyer-name")),
                deadline=parse_dt(n.get("deadline-receipt-tender-date-lot")),
                published=parse_dt(n.get("publication-date")),
                budget=float(budget) if budget else None,
                region=", ".join(n.get("place-of-performance") or [])[:60],
                procedure=str(n.get("notice-type") or ""),
                cpvs=cpv_list,
                url=links.get("ELL") or links.get("ENG") or f"https://ted.europa.eu/el/notice/{pub}/html",
            )
            t.score, t.reasons = relevance(t.title, descs, cpv_list)
            out.append(t)
        token = d.get("iterationNextToken")
        if not token:
            break
    log(f"   TED: {len(out)} results")
    return out


# --------------------------------------------------------------------------- state / output

def load_seen() -> set[str]:
    try:
        return set(json.loads(STATE_FILE.read_text(encoding="utf-8")))
    except (FileNotFoundError, ValueError):
        return set()


def save_seen(seen: set[str]) -> None:
    STATE_FILE.write_text(json.dumps(sorted(seen), ensure_ascii=False, indent=0), encoding="utf-8")


def dedupe(tenders: list[Tender]) -> list[Tender]:
    """ΚΗΜΔΗΣ often has several versions of the same notice; keep the newest per (authority, title)."""
    best: dict[tuple, Tender] = {}
    for t in tenders:
        key = (t.source, norm(t.authority), norm(t.title)[:120])
        cur = best.get(key)
        if cur is None or (t.published or datetime.min) > (cur.published or datetime.min):
            best[key] = t
    return list(best.values())


def fmt_money(v: float | None) -> str:
    return f"{v:,.0f} €".replace(",", ".") if v else "-"


def fmt_dt(d: datetime | None) -> str:
    return d.strftime("%d/%m/%Y %H:%M") if d else "-"


def write_csv(tenders: list[Tender]) -> None:
    with CSV_FILE.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Νέο", "Πηγή", "Κωδικός", "Τίτλος", "Φορέας", "Περιοχή", "Προϋπολογισμός (χωρίς ΦΠΑ)",
                    "Λήξη", "Μέρες", "Διαδικασία", "Σκορ", "Link"])
        for t in tenders:
            w.writerow(["ΝΕΟ" if t.is_new else "", t.source, t.ref, t.title, t.authority, t.region,
                        t.budget or "", fmt_dt(t.deadline), t.days_left if t.days_left is not None else "",
                        t.procedure, t.score, t.url])


def write_html(tenders: list[Tender], args, path: Path = HTML_FILE) -> None:
    rows = []
    for t in tenders:
        dl = t.days_left
        urgency = "late" if dl is not None and dl < 0 else "soon" if dl is not None and dl <= 5 else ""
        rows.append(f"""<tr class="{'new' if t.is_new else ''}" data-budget="{t.budget or 0}"
  data-deadline="{t.deadline.isoformat() if t.deadline else ''}" data-score="{t.score}">
<td>{'<span class="badge">ΝΕΟ</span>' if t.is_new else ''}<span class="src">{t.source}</span></td>
<td><a href="{html.escape(t.url)}" target="_blank" rel="noopener">{html.escape(t.title)}</a>
<div class="meta">{html.escape(t.ref)} · {html.escape(t.procedure)} · {html.escape(', '.join(t.reasons))}</div></td>
<td>{html.escape(t.authority)}<div class="meta">{html.escape(t.region)}</div></td>
<td class="num">{fmt_money(t.budget)}</td>
<td class="{urgency}">{fmt_dt(t.deadline)}<div class="meta">{'' if dl is None else ('έληξε' if dl < 0 else f'{dl} μέρες')}</div></td>
</tr>""")
    new_count = sum(t.is_new for t in tenders)
    # Same brand as the desktop app: LEDit black + logo blue (dark by default, light variant on request).
    page = f"""<!doctype html><html lang="el"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>LEDit Radar</title><link rel="icon" type="image/png" href="favicon.png">
<style>
:root{{color-scheme:dark;--bg:#000000;--card:#0e0e0e;--raised:#1a1a1a;--fg:#f2f2f2;--muted:#9a9a9a;--line:#2a2a2a;
--accent:#2e5090;--accent-hi:#4a74c9;--on-accent:#ffffff;--new:#12264a;--red:#ff6b6b}}
@media (prefers-color-scheme:light){{:root:where(:not([data-theme="dark"])){{color-scheme:light;--bg:#f7f7f5;--card:#ffffff;
--raised:#f0f0ee;--fg:#191919;--muted:#5f5f5f;--line:#e2e2df;--accent:#2e5090;--accent-hi:#2e5090;--new:#e8eefa;--red:#b42318}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 "Segoe UI",system-ui,sans-serif}}
main{{max-width:1300px;margin:0 auto;padding:24px 16px}}
h1{{font-size:24px;line-height:1.3;letter-spacing:-.01em;margin:0 0 4px}} .sub{{color:var(--muted);margin-bottom:16px}}
.sr-only{{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}}
input{{width:100%;max-width:420px;padding:8px 12px;border:1px solid var(--line);border-radius:0;background:var(--raised);color:var(--fg);margin-bottom:12px;font:inherit}}
:focus-visible{{outline:2px solid var(--accent-hi);outline-offset:2px}}
.wrap{{overflow-x:auto;background:var(--card);border:1px solid var(--line)}}
table{{border-collapse:collapse;width:100%;min-width:900px}}
th,td{{text-align:left;padding:8px 12px;border-bottom:1px solid var(--line);vertical-align:top}}
th{{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);position:sticky;top:0;background:var(--raised)}}
th button{{all:unset;cursor:pointer;display:inline-flex;gap:4px;align-items:center}} th button:focus-visible{{outline:2px solid var(--accent-hi);outline-offset:2px}}
th[aria-sort="ascending"] button::after{{content:"▲";font-size:10px}} th[aria-sort="descending"] button::after{{content:"▼";font-size:10px}}
tr.new{{background:var(--new)}} a{{color:var(--fg);font-weight:600;text-decoration:none}} a:hover{{text-decoration:underline}}
.meta{{color:var(--muted);font-size:12px;margin-top:2px}} .num{{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}}
.badge{{background:var(--accent);color:var(--on-accent);padding:1px 8px;font-size:12px;font-weight:700;margin-right:8px}}
.src{{font-size:12px;color:var(--muted)}} .soon{{color:var(--red);font-weight:600}} .late{{color:var(--muted);text-decoration:line-through}}
</style></head><body><main>
<h1>LEDit Radar</h1>
<div class="sub">{len(tenders)} διαγωνισμοί για οθόνες LED · {new_count} νέοι · τελευταίες {args.days} μέρες ·
{'μόνο ανοιχτοί' if not args.all else 'όλοι'} · ενημέρωση {datetime.now():%d/%m/%Y %H:%M}</div>
<label for="q" class="sr-only">Φίλτρο διαγωνισμών</label>
<input id="q" type="search" placeholder="Φίλτρο (φορέας, περιοχή, λέξη...)">
<div class="wrap"><table id="t"><thead><tr>
<th data-k="score" aria-sort="none"><button type="button">Πηγή</button></th><th>Τίτλος</th><th>Φορέας / Περιοχή</th>
<th data-k="budget" class="num" aria-sort="none"><button type="button">Προϋπ. (χ. ΦΠΑ)</button></th>
<th data-k="deadline" aria-sort="none"><button type="button">Λήξη</button></th>
</tr></thead><tbody>{''.join(rows)}</tbody></table></div>
</main><script>
const tb=document.querySelector('#t tbody');
document.getElementById('q').addEventListener('input',e=>{{const q=e.target.value.toLowerCase();
for(const r of tb.rows)r.style.display=r.textContent.toLowerCase().includes(q)?'':'none';}});
const ths=[...document.querySelectorAll('th[data-k]')];
ths.forEach(th=>th.querySelector('button').addEventListener('click',()=>{{
  const asc=th.getAttribute('aria-sort')!=='ascending',k=th.dataset.k;
  ths.forEach(o=>o.setAttribute('aria-sort','none'));th.setAttribute('aria-sort',asc?'ascending':'descending');
  const rs=[...tb.rows].sort((a,b)=>{{let x=a.dataset[k],y=b.dataset[k];if(k!=='deadline'){{x=+x;y=+y}}
  return (x>y?1:x<y?-1:0)*(asc?1:-1)}});rs.forEach(r=>tb.appendChild(r));}}));
</script></body></html>"""
    path.write_text(page, encoding="utf-8")


def notify_windows(title: str, message: str) -> None:
    if sys.platform != "win32":
        return
    t = title.replace("'", "''")
    m = message.replace("'", "''")
    ps = f"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml('<toast><visual><binding template="ToastGeneric"><text></text><text></text></binding></visual></toast>')
$n = $x.GetElementsByTagName('text'); $n.Item(0).InnerText = '{t}'; $n.Item(1).InnerText = '{m}'
$app = '{{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}}\\WindowsPowerShell\\v1.0\\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($x))
"""
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                       capture_output=True, timeout=30)
    except Exception:
        pass


def print_table(tenders: list[Tender]) -> None:
    if not tenders:
        log("\nΔεν βρέθηκαν διαγωνισμοί.")
        return
    log("")
    for t in tenders:
        dl = t.days_left
        left = "" if dl is None else (" (έληξε)" if dl < 0 else f" ({dl} μέρες)")
        log(f"{'[ΝΕΟ] ' if t.is_new else '      '}{t.title[:110]}")
        log(f"       {t.authority[:60]} | {fmt_money(t.budget)} | λήξη {fmt_dt(t.deadline)}{left} | {t.source}")
        log(f"       {t.url}")


# --------------------------------------------------------------------------- main

def write_feed(tenders: list[Tender], out_dir: Path, args) -> None:
    """Write <out_dir>/tenders.json (read by desktop_app.py) and <out_dir>/index.html.
    first_seen is carried over from the previous feed so "new" survives between cloud runs."""
    out_dir.mkdir(parents=True, exist_ok=True)
    feed_file = out_dir / "tenders.json"
    try:
        old = {x["id"]: x.get("first_seen") for x in json.loads(feed_file.read_text(encoding="utf-8"))["tenders"]}
    except (FileNotFoundError, ValueError, KeyError):
        old = {}
    now = datetime.now().replace(microsecond=0)

    def item(t: Tender) -> dict:
        tid = f"{t.source}:{t.ref}"
        first_seen = old.get(tid) or now.isoformat()
        t.is_new = t.is_open and datetime.fromisoformat(first_seen) >= now - timedelta(hours=48)
        return {
            "id": tid, "source": t.source, "ref": t.ref, "title": t.title, "authority": t.authority,
            "region": t.region, "budget": t.budget, "procedure": t.procedure, "url": t.url,
            "deadline": t.deadline.isoformat() if t.deadline else None,
            "published": t.published.isoformat() if t.published else None,
            "score": t.score, "reasons": t.reasons, "first_seen": first_seen,
            "category": "timing" if t.reasons[:1] in (["σύστημα χρονομέτρησης"], ["shot clock"]) else "led",
        }

    open_t = [t for t in tenders if t.is_open]
    closed_t = [t for t in tenders if not t.is_open]
    items = sorted((item(t) for t in open_t), key=lambda x: x["deadline"] or "9999")
    recent = sorted((item(t) for t in closed_t), key=lambda x: x["deadline"] or "", reverse=True)[:150]
    stamp = now.astimezone().isoformat()  # with UTC offset: cloud runs are UTC, the desktop app's own scans local time
    feed_file.write_text(json.dumps({"updated": stamp, "count": len(items), "tenders": items,
                                     "recent_days": args.days, "recent": recent},
                                    ensure_ascii=False, indent=1), encoding="utf-8")
    open_t.sort(key=lambda t: (not t.is_new, t.deadline or datetime.max))
    write_html(open_t, args, out_dir / "index.html")
    log(f"\nFeed: {feed_file} ({len(items)} ανοιχτοί, {sum(t.is_new for t in open_t)} νέοι <48h, "
        f"{len(recent)} έληξαν πρόσφατα)")


def run_once(args) -> list[Tender]:
    open_only = not args.all and not args.feed  # the feed also carries recently closed tenders
    log(f"Αναζήτηση διαγωνισμών για οθόνες LED - τελευταίες {args.days} μέρες...")
    tenders: list[Tender] = []
    tenders += fetch_kimdis(args.days, open_only, args.max_pages)
    if not args.no_ted:
        tenders += fetch_ted(args.days, open_only)

    tenders = [t for t in tenders if t.score >= args.min_score]
    if open_only:
        tenders = [t for t in tenders if t.is_open]
    if args.min_budget:
        tenders = [t for t in tenders if (t.budget or 0) >= args.min_budget]
    if args.region:
        r = norm(args.region)
        tenders = [t for t in tenders if r in norm(t.region) or r in norm(t.authority)]
    tenders = dedupe(tenders)

    if args.feed:  # cloud mode (GitHub Actions): publish a feed for the desktop app
        write_feed(tenders, Path(args.feed), args)
        return tenders

    seen = load_seen()
    for t in tenders:
        t.is_new = f"{t.source}:{t.ref}" not in seen
    tenders.sort(key=lambda t: (not t.is_new, t.deadline or datetime.max))

    print_table(tenders)
    write_html(tenders, args)
    write_csv(tenders)

    new = [t for t in tenders if t.is_new]
    if new and seen:  # don't spam a notification on the very first run
        top = new[0]
        notify_windows(f"{len(new)} νέοι διαγωνισμοί οθονών LED",
                       f"{top.title[:120]} — {top.authority[:60]}")
    save_seen(seen | {f"{t.source}:{t.ref}" for t in tenders})

    log(f"\nΣύνολο: {len(tenders)} | Νέοι: {len(new)}")
    log(f"Αναφορά: {HTML_FILE}\nCSV:     {CSV_FILE}")
    return tenders


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Βρίσκει διαγωνισμούς του ελληνικού δημοσίου για οθόνες / πινακίδες LED.")
    p.add_argument("--days", type=int, default=60, help="πόσες μέρες πίσω να ψάξει (default 60)")
    p.add_argument("--all", action="store_true", help="να δείξει και όσους έχουν λήξει")
    p.add_argument("--min-budget", type=float, default=0, help="ελάχιστος προϋπολογισμός χωρίς ΦΠΑ (€)")
    p.add_argument("--min-score", type=int, default=60,
                   help="ελάχιστο σκορ σχετικότητας 0-100 (default 60; 25-55 = πιθανές οθόνες χωρίς LED)")
    p.add_argument("--region", help="φίλτρο περιοχής/φορέα, π.χ. 'Αττική' ή 'Θεσσαλονίκη'")
    p.add_argument("--no-ted", action="store_true", help="χωρίς TED (μόνο ΚΗΜΔΗΣ)")
    p.add_argument("--max-pages", type=int, default=10, help="μέγιστες σελίδες ανά αναζήτηση ΚΗΜΔΗΣ")
    p.add_argument("--watch", type=int, metavar="MIN", help="επανέλεγχος κάθε MIN λεπτά")
    p.add_argument("--open", action="store_true", help="άνοιγμα της αναφοράς HTML στον browser")
    p.add_argument("--competitors", action="store_true",
                   help="γράφημα εταιρειών που παίρνουν δουλειές οθονών LED (από Διαύγεια)")
    p.add_argument("--since", default="2023-01-01", help="για --competitors: από ποια ημερομηνία (YYYY-MM-DD)")
    p.add_argument("--feed", metavar="DIR",
                   help="cloud mode: γράφει DIR/tenders.json + DIR/index.html για την desktop εφαρμογή")
    args = p.parse_args()

    if args.competitors:
        import competitors
        out = competitors.run(date.fromisoformat(args.since), args.min_score,
                              Path(args.feed) if args.feed else None)
        if args.open:
            webbrowser.open(out.as_uri())
        return

    run_once(args)
    if args.open:
        webbrowser.open(HTML_FILE.as_uri())
    while args.watch:
        log(f"\nΕπόμενος έλεγχος σε {args.watch} λεπτά (Ctrl+C για έξοδο)...")
        time.sleep(args.watch * 60)
        run_once(args)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
