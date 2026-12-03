"""
Competitor map from Διαύγεια: which companies win LED-display jobs from the Greek public sector.

Pulls award decisions from diavgeia.gov.gr (Δ.1 Ανάθεση, Δ.2.2 Κατακύρωση), keeps only the
ones that are about LED screens / video walls / LED signs (same filter as main_app.relevance),
groups them by the winning company's ΑΦΜ and writes:
  * competitors.html - interactive chart + table (click a company to see its jobs)
  * competitors.csv  - one row per awarded job

Run via:  python main_app.py --competitors [--since 2023-01-01]
"""

from __future__ import annotations

import base64
import csv
import html
import json
import time
import urllib.parse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from main_app import HERE, http_json, log, relevance

DIAVGEIA_SEARCH = "https://diavgeia.gov.gr/opendata/search/advanced.json"
DIAVGEIA_ORG = "https://diavgeia.gov.gr/opendata/organizations/{id}.json"
DIAVGEIA_DOC = "https://diavgeia.gov.gr/decision/view/{ada}"
ORG_CACHE = HERE / "diavgeia_orgs_cache.json"
OUT_HTML = HERE / "competitors.html"
OUT_CSV = HERE / "competitors.csv"
LOGO_DIR = HERE / "assets" / "logos"  # <ΑΦΜ>_<h>.png tiles, made by tools/logo_tiles.py

AWARD_TYPES = {"Δ.1": "Ανάθεση", "Δ.2.2": "Κατακύρωση"}
# Διαύγεια matches word forms (οθόνη = οθόνης = οθονών); the local filter does the precision work.
SUBJECT_TERMS = ["LED", "οθόνη", "video wall", "videowall", "γιγαντοοθόνη", "επιγραφή",
                 "μεταβλητών μηνυμάτων", "πίνακα αποτελεσμάτων", "scoreboard",
                 # professional sports timing (Stramatel-type systems)
                 "χρονομέτρηση", "χρονόμετρο", "χρονομετρητής", "timing", "shot clock", "photo finish"]
WINDOW_DAYS = 180  # Διαύγεια caps a search at ~6 months
# Amounts typed wrongly in Διαύγεια, checked against the decision PDF: ΑΔΑ -> correct amount (€).
AMOUNT_FIXES = {
    "ΡΒΝ0ΩΕΚ-07Ι": 11966.00,  # Δήμος Καλλιθέας / Quince: PDF says 11.966,00 €, typed "11.966.00" -> 1.196.600
}
DIRECT_AWARD_MAX = 37200  # 30.000 € + 24% ΦΠΑ: ceiling of a direct award (ν. 4412/2016 άρθρο 118)
PAGE_SIZE = 500


@dataclass
class Award:
    ada: str
    type: str
    subject: str
    date: date
    org_id: str
    org: str
    afm: str
    company: str
    amount: float | None
    score: int


def clean_name(raw: str) -> str:
    # Sole traders come as "ΕΠΩΝΥΜΟ,,ΟΝΟΜΑ,ΠΑΤΡΩΝΥΜΟ"; companies as a plain name.
    parts = [p.strip() for p in (raw or "").split(",") if p.strip()]
    return " ".join(parts) if len(parts) > 1 and "," in raw else (raw or "").strip()


def fix_amount(ada: str, dtype: str, amount: float | None) -> float | None:
    """Correct amounts mistyped in Διαύγεια.

    Clerks sometimes write the cents with a dot ("11.966.00"), which Διαύγεια stores as 1.196.600 - a
    100x error. Besides the hand-checked AMOUNT_FIXES, a direct award (Δ.1) of 1M+ with no cents whose
    hundredth is a legal direct-award amount is taken to be that typo.
    """
    if ada in AMOUNT_FIXES:
        return AMOUNT_FIXES[ada]
    if (amount and dtype == "Δ.1" and amount >= 1_000_000 and float(amount).is_integer()
            and amount / 100 <= DIRECT_AWARD_MAX):
        log(f"   ! {ada}: ποσό {amount:,.0f} € μοιάζει με λάθος πληκτρολόγησης -> {amount / 100:,.2f} €")
        return amount / 100
    return amount


def org_names(ids: set[str]) -> dict[str, str]:
    try:
        cache = json.loads(ORG_CACHE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        cache = {}
    missing = [i for i in ids if i not in cache]
    if missing:
        log(f"   Ονόματα φορέων: {len(missing)} νέα...")
    for i in missing:
        try:
            cache[i] = http_json(DIAVGEIA_ORG.format(id=urllib.parse.quote(i))).get("label", i)
        except Exception:
            cache[i] = i
        time.sleep(0.3)
    ORG_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding="utf-8")
    return cache


def fetch_awards(since: date, min_score: int) -> list[Award]:
    terms = " OR ".join(f'subject:"{t}"' for t in SUBJECT_TERMS)
    raw: dict[str, dict] = {}
    today = date.today()
    windows = []
    start = since
    while start <= today:
        end = min(start + timedelta(days=WINDOW_DAYS - 1), today)
        windows.append((start, end))
        start = end + timedelta(days=1)
    # Διαύγεια mis-handles "(type A OR type B)", so query one decision type at a time.
    for dtype, (start, end) in [(t, w) for t in AWARD_TYPES for w in windows]:
        q = (f'decisionTypeUid:"{dtype}" AND ({terms}) AND '
             f"issueDate:[DT({start}T00:00:00) TO DT({end}T23:59:59)]")
        page, got = 0, 0
        while True:
            url = f"{DIAVGEIA_SEARCH}?" + urllib.parse.urlencode({"q": q, "size": PAGE_SIZE, "page": page})
            try:
                d = http_json(url)
            except Exception as e:
                log(f"   ! Διαύγεια {start}..{end}: {e}")
                break
            batch = d.get("decisions") or []
            for x in batch:
                raw[x["ada"]] = x
            got += len(batch)
            total = (d.get("info") or {}).get("total", 0)
            if not batch or got >= total:
                break
            page += 1
            time.sleep(1)
        log(f"   Διαύγεια {AWARD_TYPES[dtype]} {start}..{end}: {got} αποφάσεις")
        time.sleep(1)

    awards: list[Award] = []
    for x in raw.values():
        subject = " ".join((x.get("subject") or "").split())
        score, _ = relevance(subject, [], [])
        if score < min_score:
            continue
        extra = x.get("extraFieldValues") or {}
        persons = [p for p in (extra.get("person") or []) if p.get("afm") or p.get("name")]
        if not persons:
            continue
        amount = fix_amount(x["ada"], x.get("decisionTypeId", ""), (extra.get("awardAmount") or {}).get("amount"))
        share = amount / len(persons) if amount else None  # consortium: split evenly
        issued = datetime.fromtimestamp((x.get("issueDate") or 0) / 1000).date()
        for p in persons:
            awards.append(Award(
                ada=x["ada"], type=AWARD_TYPES.get(x.get("decisionTypeId"), x.get("decisionTypeId", "")),
                subject=subject, date=issued, org_id=str(x.get("organizationId", "")), org="",
                afm=(p.get("afm") or "").strip(), company=clean_name(p.get("name", "")),
                amount=share, score=score))

    # Same job posted as both Ανάθεση and Κατακύρωση -> keep one (same company, buyer, amount).
    seen, unique = set(), []
    for a in sorted(awards, key=lambda a: (a.type != "Κατακύρωση", a.date)):
        key = (a.afm or a.company, a.org_id, round(a.amount or 0))
        if a.amount and key in seen:
            continue
        seen.add(key)
        unique.append(a)

    names = org_names({a.org_id for a in unique})
    for a in unique:
        a.org = names.get(a.org_id, a.org_id)
    return unique


def aggregate(awards: list[Award]) -> list[dict]:
    by: dict[str, list[Award]] = defaultdict(list)
    for a in awards:
        by[a.afm or a.company].append(a)
    rows = []
    for key, items in by.items():
        name = Counter(a.company for a in items).most_common(1)[0][0]
        orgs = Counter(a.org for a in items)
        rows.append({
            "afm": items[0].afm,
            "name": name,
            "jobs": len(items),
            "total": round(sum(a.amount or 0 for a in items), 2),
            "last": max(a.date for a in items).isoformat(),
            "buyers": len(orgs),
            "topBuyers": [o for o, _ in orgs.most_common(3)],
            "items": [{"ada": a.ada, "subject": a.subject, "date": a.date.isoformat(), "org": a.org,
                       "amount": a.amount, "type": a.type, "url": DIAVGEIA_DOC.format(ada=a.ada)}
                      for a in sorted(items, key=lambda a: a.date, reverse=True)],
        })
    rows.sort(key=lambda r: (-r["total"], -r["jobs"]))
    return rows


def write_csv(awards: list[Award]) -> None:
    with OUT_CSV.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Εταιρεία", "ΑΦΜ", "Ποσό (€)", "Ημερομηνία", "Φορέας", "Τύπος", "Θέμα", "ΑΔΑ", "Link"])
        for a in sorted(awards, key=lambda a: a.date, reverse=True):
            w.writerow([a.company, a.afm, a.amount or "", a.date.isoformat(), a.org, a.type, a.subject,
                        a.ada, DIAVGEIA_DOC.format(ada=a.ada)])


def logo_uris(afms: set[str]) -> dict[str, list]:
    """{ΑΦΜ: [data-URI, width, height]} for the companies we have a logo tile for (embedded: the page is one file)."""
    out = {}
    for afm in sorted(a for a in afms if a):
        p = LOGO_DIR / f"{afm}_42.png"
        if p.exists():
            png = p.read_bytes()
            w, h = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")  # IHDR
            out[afm] = ["data:image/png;base64," + base64.b64encode(png).decode("ascii"), w, h]
    return out


def write_html(rows: list[dict], awards: list[Award], since: date) -> None:
    total = sum(r["total"] for r in rows)
    no_amount = sum(1 for a in awards if not a.amount)
    data = json.dumps(rows, ensure_ascii=False).replace("</", "<\\/")
    page = PAGE_TEMPLATE
    for k, v in {
        "__DATA__": data,
        "__LOGOS__": json.dumps(logo_uris({r["afm"] for r in rows})),
        "__SINCE__": since.strftime("%d/%m/%Y"),
        "__UPDATED__": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "__JOBS__": str(len(awards)),
        "__COMPANIES__": str(len(rows)),
        "__TOTAL__": f"{total:,.0f} €".replace(",", "."),
        "__NOAMOUNT__": str(no_amount),
    }.items():
        page = page.replace(k, html.escape(v) if k not in ("__DATA__", "__LOGOS__") else v)
    OUT_HTML.write_text(page, encoding="utf-8")


def write_json(rows: list[dict], awards: list[Award], since: date, path: Path) -> None:
    """Data for the desktop app's competitors view."""
    path.parent.mkdir(parents=True, exist_ok=True)
    companies = [{k: v for k, v in r.items() if k != "items"} for r in rows]
    jobs = [{"ada": a.ada, "date": a.date.isoformat(), "subject": a.subject, "org": a.org,
             "company": a.company, "afm": a.afm, "amount": a.amount, "type": a.type,
             "url": DIAVGEIA_DOC.format(ada=a.ada)}
            for a in sorted(awards, key=lambda a: a.date, reverse=True)]
    path.write_text(json.dumps({"updated": datetime.now().replace(microsecond=0).isoformat(),
                                "since": since.isoformat(), "companies": companies, "awards": jobs},
                               ensure_ascii=False, indent=1), encoding="utf-8")


def run(since: date, min_score: int, out_dir: Path | None = None) -> Path:
    log(f"Διαύγεια: αναθέσεις/κατακυρώσεις για οθόνες LED από {since:%d/%m/%Y}...")
    awards = fetch_awards(since, min_score)
    rows = aggregate(awards)
    write_csv(awards)
    write_html(rows, awards, since)
    if out_dir:
        write_json(rows, awards, since, out_dir / "competitors.json")
        (out_dir / "competitors.html").write_text(OUT_HTML.read_text(encoding="utf-8"), encoding="utf-8")
        log(f"Feed: {out_dir / 'competitors.json'}")
    log(f"\n{len(awards)} αναθέσεις σε {len(rows)} εταιρείες.\nTop 15 (συνολική αξία):")
    for r in rows[:15]:
        log(f"  {r['total']:>12,.0f} €  {r['jobs']:>3} δουλειές  {r['name'][:60]}".replace(",", "."))
    log(f"\nΓράφημα: {OUT_HTML}\nCSV:     {OUT_CSV}")
    return OUT_HTML


PAGE_TEMPLATE = r"""<!doctype html><html lang="el"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>LEDit Radar · Ανταγωνιστές</title><link rel="icon" type="image/png" href="favicon.png">
<style>
:root{color-scheme:dark;--bg:#000000;--surface-1:#0e0e0e;--raised:#1a1a1a;--text-primary:#f2f2f2;--text-secondary:#9a9a9a;
--line:#2a2a2a;--grid:#1f1f1f;--accent:#2e5090;--on-accent:#ffffff;--focus:#4a74c9;
--series-1:#4a74c9;--series-1-hover:#8fb0ee;--sel:#12264a}
@media (prefers-color-scheme:light){:root:where(:not([data-theme="dark"])){color-scheme:light;--bg:#f7f7f5;
--surface-1:#ffffff;--raised:#f0f0ee;--text-primary:#191919;--text-secondary:#5f5f5f;--line:#e2e2df;--grid:#ececea;
--focus:#2e5090;--series-1:#2e5090;--series-1-hover:#4a74c9;--sel:#e8eefa}}
:root[data-theme="light"]{color-scheme:light;--bg:#f7f7f5;--surface-1:#ffffff;--raised:#f0f0ee;--text-primary:#191919;
--text-secondary:#5f5f5f;--line:#e2e2df;--grid:#ececea;--focus:#2e5090;--series-1:#2e5090;--series-1-hover:#4a74c9;--sel:#e8eefa}
:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text-primary);font:14px/1.5 "Segoe UI",system-ui,sans-serif}
main{max-width:1200px;margin:0 auto;padding:24px 16px 48px}
h1{font-size:24px;line-height:1.3;letter-spacing:-.01em;margin:0 0 4px}.sub{color:var(--text-secondary);margin:0 0 16px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-bottom:16px}
.tile{background:var(--raised);border:1px solid var(--line);padding:12px 16px}
.tile b{display:block;font-size:24px;font-variant-numeric:tabular-nums}.tile span{color:var(--text-secondary);font-size:12px}
.card{background:var(--surface-1);border:1px solid var(--line);padding:16px;margin-bottom:16px}
.controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:12px}
.controls h2{font-size:16px;line-height:1.3;margin:0 auto 0 0}
.seg{display:inline-flex;border:1px solid var(--line);overflow:hidden}
.seg button{background:transparent;color:var(--text-primary);border:0;padding:6px 12px;font:inherit;cursor:pointer}
.seg button[aria-pressed="true"]{background:var(--accent);color:var(--on-accent)}
select,input{background:var(--raised);color:var(--text-primary);border:1px solid var(--line);padding:8px 12px;font:inherit}
#chart{width:100%;overflow:hidden}
svg text{fill:var(--text-secondary);font-size:12px}svg .name{fill:var(--text-primary)}
.bar{fill:var(--series-1)}.row:hover .bar,.row.sel .bar{fill:var(--series-1-hover)}
.row{cursor:pointer}.row.sel .hit{fill:var(--sel)}.hit{fill:transparent}
#tip{position:fixed;pointer-events:none;background:var(--surface-1);color:var(--text-primary);border:1px solid var(--line);
padding:8px 12px;font-size:12px;box-shadow:0 4px 16px rgba(0,0,0,.35);display:none;max-width:320px;z-index:9}
#tip b{font-size:13px}#tip .k{color:var(--text-secondary)}
.wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;min-width:760px}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:12px;color:var(--text-secondary);text-transform:uppercase;letter-spacing:.05em}
th button{all:unset;cursor:pointer;display:inline-flex;gap:4px;align-items:center}th button:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
th[aria-sort="ascending"] button::after{content:"▲";font-size:10px}th[aria-sort="descending"] button::after{content:"▼";font-size:10px}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tbody tr.c{cursor:pointer}tbody tr.c:hover,tbody tr.c.sel{background:var(--sel)}
.muted{color:var(--text-secondary);font-size:12px}a{color:var(--series-1-hover)}
#detail h3{margin:0 0 4px;font-size:16px}#detail ul{list-style:none;margin:12px 0 0;padding:0}
#detail li{padding:8px 0;border-top:1px solid var(--line)}
.note{color:var(--text-secondary);font-size:12px;margin-top:8px}
img.logo{display:block;box-sizing:content-box;height:20px;width:auto;max-width:120px;object-fit:contain;
background:#eceef2;padding:4px 8px;border-radius:6px}
#detail h3{display:flex;align-items:center;gap:12px}#detail h3 img.logo{height:28px}
svg .card{fill:#eceef2}
</style></head><body><main>
<h1>Ποιοι παίρνουν τις δουλειές οθονών LED</h1>
<p class="sub">Αναθέσεις & κατακυρώσεις από τη Διαύγεια για οθόνες LED, video walls, γιγαντοοθόνες, πινακίδες/επιγραφές LED,
πίνακες αποτελεσμάτων · από __SINCE__ · ενημέρωση __UPDATED__</p>
<div class="tiles">
<div class="tile"><b>__COMPANIES__</b><span>εταιρείες</span></div>
<div class="tile"><b>__JOBS__</b><span>αναθέσεις</span></div>
<div class="tile"><b>__TOTAL__</b><span>συνολική αξία, όπως δηλώθηκε στη Διαύγεια (με ή χωρίς ΦΠΑ)</span></div>
</div>
<div class="card">
<div class="controls"><h2 id="ctitle">Top εταιρείες</h2>
<div class="seg" role="group" aria-label="Μέτρο">
<button type="button" data-m="total" aria-pressed="true">Αξία €</button><button type="button" data-m="jobs" aria-pressed="false">Πλήθος δουλειών</button></div>
<select id="topn" aria-label="Πόσες"><option>10</option><option selected>20</option><option>30</option></select>
</div>
<div id="chart"></div>
<p class="note">Κλικ σε μια μπάρα για να δεις τις δουλειές της εταιρείας. __NOAMOUNT__ αποφάσεις δεν είχαν δηλωμένο ποσό
(μετράνε στο πλήθος, όχι στην αξία).</p>
</div>
<div class="card" id="detail" hidden></div>
<div class="card">
<div class="controls"><h2>Όλες οι εταιρείες</h2><label for="q" class="sr-only">Αναζήτηση εταιρείας</label><input id="q" type="search" placeholder="Αναζήτηση εταιρείας / ΑΦΜ / φορέα"></div>
<div class="wrap"><table><thead><tr><th data-k="name" aria-sort="none"><button type="button">Εταιρεία</button></th><th data-k="afm" aria-sort="none"><button type="button">ΑΦΜ</button></th>
<th data-k="jobs" class="n" aria-sort="none"><button type="button">Δουλειές</button></th><th data-k="total" class="n" aria-sort="descending"><button type="button">Αξία €</button></th><th data-k="buyers" class="n" aria-sort="none"><button type="button">Φορείς</button></th>
<th data-k="last" aria-sort="none"><button type="button">Τελευταία</button></th><th>Κύριοι πελάτες</th></tr></thead><tbody id="tb"></tbody></table></div>
</div>
<div id="tip"></div>
</main><script>
const DATA=__DATA__;
const LOGOS=__LOGOS__;  // ΑΦΜ -> [data URI, w, h]: the logo replaces the company name where we have one
const logoImg=r=>{const L=LOGOS[r.afm];return L?`<img class="logo" src="${L[0]}" alt="${esc(r.name)}" title="${esc(r.name)}">`:''};
const eur=v=>v?new Intl.NumberFormat('el-GR',{maximumFractionDigits:0}).format(v)+' €':'—';
const num=v=>new Intl.NumberFormat('el-GR').format(v);
const fdate=s=>s.split('-').reverse().join('/');
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let metric='total',sel=null,sortK='total',sortAsc=false;
const tip=document.getElementById('tip');

function niceMax(v){if(v<=0)return 1;const p=Math.pow(10,Math.floor(Math.log10(v)));for(const m of[1,2,2.5,5,10])if(m*p>=v)return m*p;return 10*p}
function short(v){return metric==='jobs'?num(v):v>=1e6?(v/1e6).toLocaleString('el-GR',{maximumFractionDigits:1})+'M':v>=1e3?Math.round(v/1e3)+'k':String(Math.round(v))}

function drawChart(){
  const n=+document.getElementById('topn').value;
  const rows=[...DATA].sort((a,b)=>b[metric]-a[metric]||b.jobs-a.jobs).slice(0,n).filter(r=>r[metric]>0);
  document.getElementById('ctitle').textContent=`Top ${rows.length} εταιρείες · ${metric==='total'?'συνολική αξία':'πλήθος δουλειών'}`;
  const el=document.getElementById('chart'),W=el.clientWidth||900,narrow=W<640;
  const labelW=narrow?Math.min(170,W*.42):300,rowH=26,barH=16,top=22,right=16;
  const H=top+rows.length*rowH+4,plotW=Math.max(60,W-labelW-right),max=niceMax(Math.max(...rows.map(r=>r[metric]),1));
  const x=v=>labelW+v/max*plotW;
  let s=`<svg width="${W}" height="${H}" role="img" aria-label="Οριζόντιο γράφημα: top εταιρείες ανά ${metric==='total'?'αξία':'πλήθος'}">`;
  for(let i=0;i<=4;i++){const v=max*i/4,xx=x(v);
    s+=`<line x1="${xx}" x2="${xx}" y1="${top-6}" y2="${H}" stroke="var(--grid)" stroke-width="1"/>`;
    s+=`<text x="${xx}" y="12" text-anchor="${i===0?'start':i===4?'end':'middle'}">${short(v)}</text>`}
  rows.forEach((r,i)=>{const y=top+i*rowH,w=Math.max(2,x(r[metric])-labelW),nm=r.name.length>(narrow?22:40)?r.name.slice(0,narrow?21:39)+'…':r.name;
    const key=r.afm||r.name,L=LOGOS[r.afm],lh=rowH-10,lw=L?Math.min(L[1]*lh/L[2],labelW-30):0;
    const label=L?`<rect class="card" x="${labelW-18-lw}" y="${y+1}" width="${lw+12}" height="${rowH-2}" rx="5"/>`+
       `<image href="${L[0]}" x="${labelW-12-lw}" y="${y+5}" width="${lw}" height="${lh}" preserveAspectRatio="xMidYMid meet"/>`:
       `<text class="name" x="${labelW-10}" y="${y+rowH/2+4}" text-anchor="end">${esc(nm)}</text>`;
    s+=`<g class="row${sel===key?' sel':''}" data-key="${esc(key)}"><rect class="hit" x="0" y="${y}" width="${W}" height="${rowH}"/>`+label+
       `<path class="bar" d="M${labelW},${y+(rowH-barH)/2} h${Math.max(0,w-4)} a4,4 0 0 1 4,4 v${barH-8} a4,4 0 0 1 -4,4 h-${Math.max(0,w-4)} z"/></g>`});
  s+=`<line x1="${labelW}" x2="${labelW}" y1="${top-6}" y2="${H}" stroke="var(--text-secondary)" stroke-width="1"/></svg>`;
  el.innerHTML=s;
  el.querySelectorAll('.row').forEach(g=>{const r=DATA.find(d=>(d.afm||d.name)===g.dataset.key);
    g.addEventListener('mousemove',e=>{tip.innerHTML=`<b>${esc(r.name)}</b><br><span class="k">ΑΦΜ</span> ${esc(r.afm||'—')}<br>`+
      `<span class="k">Αξία</span> ${eur(r.total)} · <span class="k">Δουλειές</span> ${r.jobs}<br><span class="k">Φορείς</span> ${r.buyers} · <span class="k">Τελευταία</span> ${fdate(r.last)}`;
      tip.style.display='block';const tx=Math.min(e.clientX+14,innerWidth-tip.offsetWidth-8);tip.style.left=tx+'px';tip.style.top=(e.clientY+14)+'px'});
    g.addEventListener('mouseleave',()=>tip.style.display='none');
    g.addEventListener('click',()=>select(g.dataset.key,true))});
}

function select(key,scroll){sel=key;const r=DATA.find(d=>(d.afm||d.name)===key);const d=document.getElementById('detail');
  d.hidden=false;d.innerHTML=`<h3>${logoImg(r)}<span>${esc(r.name)}</span></h3><div class="muted">ΑΦΜ ${esc(r.afm||'—')} · ${r.jobs} δουλειές · ${eur(r.total)} · ${r.buyers} φορείς</div><ul>`+
   r.items.map(i=>`<li><a href="${esc(i.url)}" target="_blank" rel="noopener">${esc(i.subject)}</a><div class="muted">${fdate(i.date)} · ${esc(i.org)} · ${esc(i.type)} · ${eur(i.amount)}</div></li>`).join('')+'</ul>';
  drawChart();drawTable();if(scroll)d.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'nearest'})}

function drawTable(){const q=document.getElementById('q').value.toLowerCase();
  const rows=DATA.filter(r=>!q||(r.name+' '+r.afm+' '+r.topBuyers.join(' ')).toLowerCase().includes(q))
   .sort((a,b)=>{let x=a[sortK],y=b[sortK];if(typeof x==='string')return x.localeCompare(y,'el')*(sortAsc?1:-1);return(x-y)*(sortAsc?1:-1)});
  document.getElementById('tb').innerHTML=rows.map(r=>{const k=r.afm||r.name;return `<tr class="c${sel===k?' sel':''}" data-key="${esc(k)}" tabindex="0"><td>${LOGOS[r.afm]?logoImg(r):esc(r.name)}</td><td>${esc(r.afm)}</td>`+
   `<td class="n">${r.jobs}</td><td class="n">${eur(r.total)}</td><td class="n">${r.buyers}</td><td>${fdate(r.last)}</td><td class="muted">${esc(r.topBuyers.join(' · '))}</td></tr>`}).join('');
  document.querySelectorAll('#tb tr').forEach(tr=>{tr.onclick=()=>select(tr.dataset.key,true);
    tr.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select(tr.dataset.key,true)}}})}

document.querySelectorAll('.seg button').forEach(b=>b.onclick=()=>{metric=b.dataset.m;
  document.querySelectorAll('.seg button').forEach(o=>o.setAttribute('aria-pressed',o===b));drawChart()});
document.getElementById('topn').onchange=drawChart;
document.getElementById('q').oninput=drawTable;
const ths=[...document.querySelectorAll('th[data-k]')];
ths.forEach(th=>th.querySelector('button').onclick=()=>{const k=th.dataset.k;sortAsc=sortK===k?!sortAsc:(k==='name'||k==='afm');sortK=k;
  ths.forEach(o=>o.setAttribute('aria-sort',o===th?(sortAsc?'ascending':'descending'):'none'));drawTable()});
addEventListener('resize',()=>{clearTimeout(window._r);window._r=setTimeout(drawChart,120)});
drawChart();drawTable();
</script></body></html>"""
