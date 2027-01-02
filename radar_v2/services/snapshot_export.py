"""
LEDit Radar 2.0 - read-only data snapshot for the Stage A interface.

Reads (never writes):
  * the published Radar feeds, same format as https://ledit-ltd.github.io/led-radar/
      - docs/tenders.json, docs/competitors.json in this repository (default), or
      - the live production feed with --live
  * the existing desktop app's local state in %APPDATA%\\LEDitRadar  (seen.json = read/unread history, config.json)
  * the municipalities SQLite database in %APPDATA%\\LEDitRadar\\municipalities (opened with mode=ro)

Writes ONE folder, outside the public repository:
  %LOCALAPPDATA%\\LEDitRadar\\radar_v2\\snapshot\\*.json

The Vite dev server serves that folder at /snapshot/. Nothing here is ever published.

Usage:  python radar_v2/services/snapshot_export.py [--offline]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import unicodedata
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FEEDS = REPO / "docs"
LIVE = "https://ledit-ltd.github.io/led-radar/"
APPDATA = Path(os.environ.get("APPDATA", Path.home()))
LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA", APPDATA))
RADAR_DATA = APPDATA / "LEDitRadar"                       # existing app (read-only for us)
MUNI_DB = Path(os.environ.get("MUNICIPALITIES_DATA_DIR") or RADAR_DATA / "municipalities") / "municipalities.sqlite"
OUT = LOCALAPPDATA / "LEDitRadar" / "radar_v2" / "snapshot"

if REPO in OUT.resolve().parents:  # same privacy rule as the municipalities module
    sys.exit("Snapshot folder must be outside the public repository.")


# ------------------------------------------------------------------ helpers

LATIN_LOOKALIKE = str.maketrans("AaBEeHIiKkMNOoPpTXxYyZ", "ΑαΒΕεΗΙιΚκΜΝΟοΡρΤΧχΥυΖ")


def norm(s: str | None) -> str:
    """Upper-case Greek without accents; Latin look-alike letters folded to Greek (feeds mix them)."""
    s = unicodedata.normalize("NFD", (s or "").translate(LATIN_LOOKALIKE))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", s.upper()).strip()


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def fetch_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "LEDit-Radar-2.0-snapshot"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def write(name: str, data) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = OUT / f"{name}.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(OUT / name)


# ------------------------------------------------------------------ municipalities (read-only)

def load_municipalities() -> dict | None:
    if not MUNI_DB.exists():
        return None
    con = sqlite3.connect(f"file:{MUNI_DB.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    q = lambda sql, *a: [dict(r) for r in con.execute(sql, a)]
    munis = q("""SELECT id, official_code, name_el, name_en, afm, diavgeia_uid, kimdis_key, region, regional_unit,
                        postal_address, postal_code, website, general_email, general_phone, active,
                        discovery_status, last_checked_at, updated_at FROM municipalities ORDER BY name_el""")
    contacts = q("""SELECT c.id, c.municipality_id, c.contact_name, c.job_title, c.email, c.phone, c.contact_type,
                           c.verification_status, c.confidence_score, c.manually_verified, c.do_not_contact,
                           c.active, c.first_seen_at, c.last_seen_at, d.department_type, d.department_name_el
                    FROM contacts c LEFT JOIN departments d ON d.id = c.department_id""")
    sources = q("""SELECT contact_id, source_url, source_type, source_title, extracted_at FROM contact_sources""")
    by_contact: dict[int, list] = {}
    for s in sources:
        by_contact.setdefault(s["contact_id"], []).append(s)
    for c in contacts:
        c["sources"] = by_contact.get(c["id"], [])
    departments = q("SELECT municipality_id, department_type, department_name_el, website_url FROM departments")
    links = q("""SELECT municipality_id, source, external_reference, match_method, confidence_score, review_status,
                        stage, procurement_group, event_date, title, amount, supplier, url
                 FROM municipality_procurement_links""")
    runs = q("""SELECT r.id, r.municipality_id, m.name_el, r.started_at, r.completed_at, r.status, r.pages_scanned,
                       r.contacts_found, r.contacts_updated, r.errors
                FROM discovery_runs r JOIN municipalities m ON m.id = r.municipality_id ORDER BY r.started_at""")
    registry = q("""SELECT municipality_id, field, source, source_url, retrieved_at FROM registry_sources""")
    con.close()
    return {"municipalities": munis, "contacts": contacts, "departments": departments,
            "procurement_links": links, "discovery_runs": runs, "registry_sources": registry,
            "database_file": MUNI_DB.name, "database_modified": datetime.fromtimestamp(
                MUNI_DB.stat().st_mtime).isoformat(timespec="seconds")}


def tender_regions(tenders: list[dict], munis: list[dict]) -> None:
    """Attach the administrative region (Περιφέρεια) to each tender, when its free-text location names a
    a region, regional unit or municipality of the registry. Approximate, word by word: same number of words, and
    each word equal once its case ending is dropped (the feeds say «Κεντρικός Τομέας», the registry «ΚΕΝΤΡΙΚΟΥ
    ΤΟΜΕΑ»; «Χανιά» / «ΧΑΝΙΩΝ»). The first part of the text that points to exactly ONE region decides.
    The method is stored per tender and shown in the UI."""
    def words(s: str) -> list[str]:
        return [w for w in re.split(r"[\s\-.]+", norm(s).replace("ΔΗΜΟΣ ", "")) if w]

    def same(a: list[str], b: list[str]) -> bool:
        if len(a) != len(b):
            return False
        for x, y in zip(a, b):
            n = max(3, min(len(x), len(y)) - 2)
            if len(x) < 3 or x[:n] != y[:n]:
                return False
        return True

    tables = [(kind, [(words(m[field]), m["region"]) for m in munis if m.get(field)])
              for kind, field in (("region", "region"), ("regional_unit", "regional_unit"),
                                  ("municipality_name", "name_el"))]
    for t in tenders:
        found, method = set(), None
        for token in re.split(r"[,/]", t.get("region") or ""):
            tw = words(token)
            if not tw or (len(tw) == 1 and len(tw[0]) < 4):
                continue
            for kind, table in tables:
                hits = {region for w, region in table if same(tw, w)}
                if hits:
                    break
            if len(hits) == 1:
                found, method = hits, kind
                break
        t["admin_region"] = sorted(found)[0] if len(found) == 1 else None
        t["admin_region_method"] = method if len(found) == 1 else None


# ------------------------------------------------------------------ main

def intel_model() -> dict:
    """Read-only copy of the contacts-intelligence model (same shape as the private service's /api/data)."""
    try:
        sys.path.insert(0, str(Path(__file__).parent))
        import contact_model
        import intel as intel_rules
        m = contact_model.load()
        return {k: m[k] for k in ("municipalities", "contacts", "coverage", "generated_at", "database_modified",
                                  "inactive_contacts")} | {"roles": intel_rules.ROLES, "tiers": intel_rules.TIER_LABEL}
    except Exception as e:  # noqa: BLE001 - the rest of the snapshot is still useful
        print(f"intel.json skipped: {type(e).__name__}: {e}")
        return {}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="do not try the production feed")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    # Same order the existing app uses: live feed, else its offline cache; docs/ as the last resort.
    def feed(name: str, cache: str):
        if not args.offline:
            try:
                return fetch_json(LIVE + name), LIVE + name
            except Exception as e:  # offline / blocked
                print(f"Live {name} unavailable ({e}); using the cached copy.")
        cached = read_json(RADAR_DATA / cache)
        if cached:
            return cached, str(RADAR_DATA / cache)
        return read_json(FEEDS / name), str(FEEDS / name)

    tenders, t_origin = feed("tenders.json", "last_feed.json")
    competitors, c_origin = feed("competitors.json", "last_competitors.json")
    origin = {"tenders": t_origin, "competitors": c_origin}

    muni = load_municipalities()
    all_t = (tenders or {}).get("tenders", []) + (tenders or {}).get("recent", [])
    if muni:
        tender_regions(all_t, muni["municipalities"])

    seen = read_json(RADAR_DATA / "seen.json", [])
    config = read_json(RADAR_DATA / "config.json", {})
    write("tenders.json", tenders or {})
    write("competitors.json", competitors or {})
    write("municipalities.json", muni or {})
    write("intel.json", intel_model() if muni else {})
    write("user_state.json", {"seen": seen, "feed_url": config.get("feed_url"),
                              "source": str(RADAR_DATA / "seen.json")})
    write("meta.json", {"exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "feed_origin": origin, "municipalities_db": bool(muni),
                        # competitor logos already in the repo (assets/logos/<ΑΦΜ>_<px>.png), so the UI only asks for files that exist
                        "logos": sorted({p.name.split("_")[0] for p in (REPO / "assets" / "logos").glob("*_*.png")}),
                        "counts": {"open": len((tenders or {}).get("tenders", [])),
                                   "recent": len((tenders or {}).get("recent", [])),
                                   "companies": len((competitors or {}).get("companies", [])),
                                   "awards": len((competitors or {}).get("awards", [])),
                                   "municipalities": len(muni["municipalities"]) if muni else 0,
                                   "contacts": len(muni["contacts"]) if muni else 0,
                                   "seen": len(seen)}})
    print(f"Snapshot written to {OUT}")
    print(json.dumps(read_json(OUT / "meta.json")["counts"], ensure_ascii=False))


if __name__ == "__main__":
    main()
