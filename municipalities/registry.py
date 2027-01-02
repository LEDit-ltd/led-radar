"""National registry of municipalities from official public sources.

  ELSTAT    decision 9429/Β4-2116/2022 (ΦΕΚ Β 6951/30-12-2022): the authoritative list with codes and regional units
  KEDE      directory of the Central Union of Municipalities: region, address, phone, e-mail, website
  DIAVGEIA  organisation registry: ΑΦΜ, UID, website
  KIMDIS    organisation key, stored only when a real notice carries the same ΑΦΜ

ELSTAT defines which municipalities exist; the others only add fields. What no source gives stays NULL.
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from difflib import SequenceMatcher
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Config
from .models import Municipality, MunicipalityAlias, RegistrySource, now
from .normalizer import fold, municipality_key, norm, normalize_email, normalize_phone

# ELSTAT publishes the decision as a scanned/PDF gazette issue; this page carries its full text with the codes.
ELSTAT_URL = "https://www.e-nomothesia.gr/autodioikese-demoi/apophase-elstat-9429-b4-2116-2022.html"
KEDE_URL = "https://kede.gr/dimoi/"
DIAVGEIA_URL = "https://diavgeia.gov.gr/opendata/organizations.json?category=MUNICIPALITY&status=active"
KIMDIS_URL = "https://cerpp.eprocurement.gov.gr/khmdhs-opendata/notice?page=0"
FIELDS = ("official_code", "name_el", "region", "regional_unit", "afm", "diavgeia_uid", "kimdis_key", "website",
          "postal_address", "postal_code", "general_phone", "general_email")


@dataclass
class Entry:
    """One municipality being assembled. values[field][source] = (value, url)."""
    name: str
    unit: str
    values: dict = field(default_factory=dict)
    aliases: set = field(default_factory=set)  # (alias, source)

    def put(self, fld: str, source: str, value, url: str) -> None:
        if value:
            self.values.setdefault(fld, {})[source] = (value, url)

    def get(self, fld: str, *order: str):
        src = self.values.get(fld, {})
        return next((src[s][0] for s in order if s in src), None)


# ---------------------------------------------------------------- parsers

def parse_elstat(html: str) -> list[dict]:
    """Rows are '<code> <description>': 1-2 digits = regional unit, 3-4 = municipality, 5-6 = municipal unit."""
    out, unit = [], ""
    for tr in BeautifulSoup(html, "lxml").find_all("tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        if len(cells) < 2 or not cells[0].isdigit():
            continue
        code, name = cells[0], " ".join(cells[1].split())
        name = re.sub(r"^ΔΗΜΟΣ(?=[Α-Ω])", "ΔΗΜΟΣ ", name)  # the source has a "ΔΗΜΟΣΤΗΛΟΥ"
        if len(code) <= 2:
            unit = re.sub(r"^ΠΕΡΙΦΕΡΕΙΑΚΗ ΕΝΟΤΗΤΑ\s+", "", fold(name))
        elif len(code) <= 4 and fold(name).startswith("ΔΗΜΟΣ"):
            out.append({"code": code.zfill(4), "name": name, "unit": unit})
    return out


# Mail / hosting providers that some registry records give as the "website".
NOT_A_SITE = {"gmail.com", "otenet.gr", "yahoo.gr", "yahoo.com", "hotmail.com", "facebook.com", "gov.gr", "ypes.gr",
              "syzefxis.gov.gr", "diavgeia.gov.gr"}


def clean_url(u: str | None) -> str | None:
    u = (u or "").strip()
    if not u:
        return None
    if not re.match(r"https?://", u, re.I):
        u = "https://" + u
    p = urlsplit(u)
    host = (p.hostname or "").lower()
    if re.sub(r"^www\.", "", host) in NOT_A_SITE:
        return None
    return f"{p.scheme.lower()}://{host}{p.path if p.path not in ('', '/') else ''}" if "." in host else None


def bare_host(u: str | None) -> str:
    return re.sub(r"^www\d?\.", "", (urlsplit(clean_url(u) or "").hostname or ""))


def parse_kede(html: str) -> list[dict]:
    out = []
    for h2 in BeautifulSoup(html, "lxml").find_all("h2"):
        title, table = fold(h2.get_text(" ", strip=True)), h2.find_next("table")
        if not title.startswith("ΠΕΡΙΦΕΡΕΙΑ") or table is None:
            continue
        region = re.sub(r"^ΠΕΡΙΦΕΡΕΙΑ\s+", "", title)
        for th in table.find_all("th", scope="row"):
            td = th.parent.find_all("td")
            if len(td) < 5:
                continue
            small = th.find("small")
            unit = re.sub(r"^Π\.? ?Ε\.?\s*", "", fold(small.get_text(" ", strip=True))) if small else ""
            if small:
                small.extract()
            address = ", ".join(td[1].get_text("\n", strip=True).split("\n"))
            pc = re.search(r"\b(\d{3}) ?(\d{2})\b(?=\s+\D)", address)
            tel = td[2].find("a", href=re.compile("^tel:"))
            mail = td[3].find("a", href=re.compile("^mailto:"))
            site = td[4].find("a", href=True)
            out.append({"name": " ".join(th.get_text(" ", strip=True).split()), "unit": unit, "region": region,
                        "address": address or None, "postal_code": "".join(pc.groups()) if pc else None,
                        "phone": normalize_phone(tel["href"][4:]) if tel else None,
                        "email": normalize_email(mail["href"][7:]) if mail else None,
                        "website": clean_url(site["href"]) if site else None})
    return out


def parse_diavgeia(data: dict) -> list[dict]:
    """Active municipalities. When reformed municipalities kept the ΑΦΜ of the one they replaced, both records
    are still 'active'; the most recently founded is the current one."""
    best: dict[str, dict] = {}
    for o in data.get("organizations", []):
        if o.get("category") != "MUNICIPALITY" or o.get("status") != "active":
            continue
        afm = (o.get("vatNumber") or "").strip()
        rank = (int(o.get("fekYear") or 0), int(o["uid"]))
        row = {"uid": o["uid"], "name": " ".join(o["label"].split()), "website": clean_url(o.get("website")),
               "afm": afm if valid_afm(afm) else None, "rank": rank}
        cur = best.get(afm or o["uid"])
        if cur is None or rank > cur["rank"]:
            best[afm or o["uid"]] = row
    return list(best.values())


def valid_afm(afm: str | None) -> bool:
    """Nine digits with a correct check digit."""
    if not re.fullmatch(r"\d{9}", afm or "") or afm == "000000000":
        return False
    return sum(int(d) << (8 - i) for i, d in enumerate(afm[:8])) % 11 % 10 == int(afm[8])


# ---------------------------------------------------------------- matching

def similar(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def combine(elstat: list[dict], kede: list[dict], diavgeia: list[dict]) -> tuple[list[Entry], dict]:
    """Join the three lists one-to-one. Pairs that are not certain are reported, never guessed."""
    entries = []
    for r in elstat:
        e = Entry(municipality_key(r["name"]), municipality_key(r["unit"]))
        e.put("official_code", "ELSTAT", r["code"], ELSTAT_URL)
        e.put("name_el", "ELSTAT", r["name"], ELSTAT_URL)
        e.put("regional_unit", "ELSTAT", r["unit"], ELSTAT_URL)
        e.aliases.add((e.name, "ELSTAT"))
        entries.append(e)

    # KEDE: exact name (regional unit as tie-break), then the closest spelling.
    left, open_e = [], list(entries)
    for k in kede:
        key, unit = municipality_key(k["name"]), municipality_key(k["unit"])
        c = [e for e in open_e if e.name == key]
        if len(c) > 1:
            c = sorted(c, key=lambda e: -similar(e.unit, unit))[:1]
        if c:
            open_e.remove(c[0])
            _add_kede(c[0], k)
        else:
            left.append(k)
    fuzzy = []
    for k in list(left):
        key, unit = municipality_key(k["name"]), municipality_key(k["unit"])
        ranked = sorted(((0.75 * _name_score(e.name, key) + 0.25 * similar(e.unit, unit), e) for e in open_e),
                        key=lambda x: -x[0])
        if ranked and ranked[0][0] >= 0.8 and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= 0.08):
            e = ranked[0][1]
            open_e.remove(e)
            left.remove(k)
            _add_kede(e, k)
            fuzzy.append(f"KEDE '{k['name']}' = ELSTAT '{e.name}' ({ranked[0][0]:.2f})")

    # Diavgeia has no region: use name + website, both against ELSTAT/KEDE.
    d_left, open_d = [], list(entries)
    for d in diavgeia:
        key, host = municipality_key(d["name"]), bare_host(d["website"])
        c = [e for e in open_d if key in {a for a, _ in e.aliases}]
        if len(c) > 1:
            by_host = [e for e in c if host and host == bare_host(e.get("website", "KEDE"))]
            hint = norm(" ".join(re.findall(r"\((.*?)\)", d["name"])))
            c = by_host or [e for e in c if hint and similar(hint, norm(e.get("region", "KEDE"))) > 0.8]
        if len(c) == 1:
            open_d.remove(c[0])
            _add_diavgeia(c[0], d)
        else:
            d_left.append(d)
    for d in list(d_left):  # second pass: same website, or the only unmatched one with (nearly) that name
        key, host = municipality_key(d["name"]), bare_host(d["website"])
        c = [e for e in open_d if host and host == bare_host(e.get("website", "KEDE"))]
        how = "same website"
        if len(c) != 1:
            ranked = sorted(((max(_name_score(a, key) for a, _ in e.aliases), e) for e in open_d), key=lambda x: -x[0])
            ok = ranked and ranked[0][0] >= 0.8 and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= 0.08)
            c, how = ([ranked[0][1]], f"{ranked[0][0]:.2f}") if ok else ([], "")
        if c:
            open_d.remove(c[0])
            d_left.remove(d)
            _add_diavgeia(c[0], d)
            fuzzy.append(f"DIAVGEIA '{d['name']}' = ELSTAT '{c[0].name}' ({how})")

    report = {"counts": {"ELSTAT": len(elstat), "KEDE": len(kede), "DIAVGEIA": len(diavgeia)},
              "unmatched": {"ELSTAT_without_KEDE": [e.name for e in open_e], "KEDE": [k["name"] for k in left],
                            "ELSTAT_without_DIAVGEIA": [e.name for e in open_d],
                            "DIAVGEIA": [d["name"] for d in d_left]},
              "matched_by_similarity": fuzzy}
    return entries, report


def _name_score(a: str, b: str) -> float:
    """Spelling similarity; one name contained in the other as whole words ('ΣΑΜΟΘΡΑΚΗΣ' / 'ΝΗΣΟΥ ...') is 0.9."""
    wa, wb = set(a.split()), set(b.split())
    if wa and wb and (wa <= wb or wb <= wa):
        return 0.9
    return max(similar(a, b), similar(" ".join(sorted(wa)), " ".join(sorted(wb))))


def _add_kede(e: Entry, k: dict) -> None:
    e.aliases.add((municipality_key(k["name"]), "KEDE"))
    for fld, key in (("region", "region"), ("website", "website"), ("postal_address", "address"),
                     ("postal_code", "postal_code"), ("general_phone", "phone"), ("general_email", "email")):
        e.put(fld, "KEDE", k[key], KEDE_URL)


def _add_diavgeia(e: Entry, d: dict) -> None:
    e.aliases.add((municipality_key(d["name"]), "DIAVGEIA"))
    for fld, key in (("afm", "afm"), ("diavgeia_uid", "uid"), ("website", "website")):
        e.put(fld, "DIAVGEIA", d[key], DIAVGEIA_URL)


# ---------------------------------------------------------------- fetch / store

def fetch(cfg: Config, url: str, name: str) -> tuple[str, str]:
    """(text, 'live' | 'cached copy of <date>'): the last good copy is kept for when a source is down."""
    path = cfg.cache_dir / f"registry_{name}"
    for attempt in range(3):
        try:
            r = requests.get(url, headers={"User-Agent": cfg.user_agent}, timeout=(cfg.connect_timeout, 60))
            r.raise_for_status()
            r.encoding = "utf-8"
            path.write_text(r.text, encoding="utf-8")
            return r.text, "live"
        except requests.RequestException:
            if attempt == 2 and not path.exists():
                raise
            time.sleep(3 * (attempt + 1))
    return path.read_text(encoding="utf-8"), f"cached copy of {date.fromtimestamp(path.stat().st_mtime)}"


def fetch_kimdis_keys(cfg: Config, wanted: dict[str, str], log=print) -> dict[str, str]:
    """{ΑΦΜ: ΚΗΜΔΗΣ organisation key} seen on real notices. wanted = {ΑΦΜ: Diavgeia UID}.

    ΚΗΜΔΗΣ can be searched by organisation key, which for municipalities is normally the Diavgeia UID. That is
    only the search term: a key is accepted when the returned notice has the expected ΑΦΜ.
    """
    found: dict[str, str] = {}
    for days_back in (0, 90, 180, 270):
        end = date.today() - timedelta(days=days_back)
        period = {"dateFrom": str(end - timedelta(days=89)), "dateTo": str(end)}
        todo = [a for a in wanted if a not in found]
        while todo:
            batch, todo = todo[:20], todo[20:]
            for _ in range(8):  # one page shows 50 notices: ask again without the organisations already seen
                uids = [wanted[a] for a in batch if a not in found]
                if not uids:
                    break
                rows = _kimdis_page(cfg, {**period, "organizations": uids})
                new = {n["organizationVatNumber"]: n["organization"]["key"] for n in rows
                       if n.get("organizationVatNumber") in wanted and (n.get("organization") or {}).get("key")}
                fresh = {a: k for a, k in new.items() if a not in found}
                found.update(fresh)
                if not fresh:
                    break
        log(f"  ΚΗΜΔΗΣ {period['dateFrom']}..{period['dateTo']}: {len(found)}/{len(wanted)} keys confirmed")
        if len(found) == len(wanted):
            break
    return found


def _kimdis_page(cfg: Config, body: dict) -> list[dict]:
    delay = 5.0
    for _ in range(6):
        time.sleep(1.5)
        try:
            r = requests.post(KIMDIS_URL, json=body, timeout=(cfg.connect_timeout, 60),
                              headers={"User-Agent": cfg.user_agent, "Accept": "application/json"})
        except requests.RequestException:
            r = None
        if r is not None and r.status_code == 200:
            return r.json().get("content") or []
        if r is not None and r.status_code == 404:  # "No notices found"
            return []
        wait = (r is not None and r.headers.get("Retry-After")) or delay
        time.sleep(min(float(wait) if str(wait).replace(".", "").isdigit() else delay, 60))
        delay *= 2
    return []


def store(s: Session, entries: list[Entry]) -> tuple[int, int]:
    """Insert / update. Fields with a MANUAL provenance row are never touched. Returns (created, updated)."""
    created = updated = 0
    order = {"website": ("KEDE", "DIAVGEIA")}
    for e in entries:
        vals = {f: e.get(f, *order.get(f, tuple(e.values.get(f, ())))) for f in FIELDS}
        m = s.scalar(select(Municipality).where(Municipality.official_code == vals["official_code"]))
        is_new = m is None
        if is_new:
            m = Municipality(official_code=vals["official_code"], name_el=vals["name_el"], normalized_name=e.name)
            s.add(m)
            s.flush()
            created += 1
        rows = {(r.field, r.source): r for r in m.registry_sources}
        manual = {f for (f, src) in rows if src == "MANUAL"}
        changed = False
        for f, v in vals.items():
            if v and f not in manual and getattr(m, f) != v:
                setattr(m, f, v)
                changed = True
        updated += changed and not is_new
        for f, by_source in e.values.items():
            for src, (v, url) in by_source.items():
                row = rows.get((f, src))
                if row is None:
                    m.registry_sources.append(RegistrySource(field=f, source=src, value=v, source_url=url))
                else:
                    row.value, row.source_url, row.retrieved_at = v, url, now()
        have = {(a.alias, a.source) for a in m.aliases}
        for alias, src in e.aliases - have:
            m.aliases.append(MunicipalityAlias(alias=alias, source=src, verified=True))
    return created, updated


def import_registry(cfg: Config, s: Session, with_kimdis: bool = True, log=print) -> dict:
    texts, origin = {}, {}
    for name, url in (("elstat.html", ELSTAT_URL), ("kede.html", KEDE_URL), ("diavgeia.json", DIAVGEIA_URL)):
        texts[name], how = fetch(cfg, url, name)
        origin[url] = how
        log(f"  {url}: {how}")
    entries, report = combine(parse_elstat(texts["elstat.html"]), parse_kede(texts["kede.html"]),
                              parse_diavgeia(json.loads(texts["diavgeia.json"])))
    if not entries:
        raise RuntimeError("The authoritative list could not be read (page layout changed?); nothing was imported.")
    if with_kimdis:
        wanted = {e.get("afm", "DIAVGEIA"): e.get("diavgeia_uid", "DIAVGEIA") for e in entries
                  if e.get("afm", "DIAVGEIA")}
        keys = fetch_kimdis_keys(cfg, wanted, log)
        for e in entries:
            e.put("kimdis_key", "KIMDIS", keys.get(e.get("afm", "DIAVGEIA")), KIMDIS_URL)
    created, updated = store(s, entries)
    codes = {e.get("official_code", "ELSTAT") for e in entries}
    for m in s.scalars(select(Municipality).where(Municipality.active)):
        if m.official_code not in codes:  # no longer in the authoritative list: keep the row, flag it
            m.active = False
    s.commit()
    report.update(coverage(s), sources=origin, created=created, updated=updated, generated_at=now().isoformat())
    report["authoritative_total"] = report["counts"]["ELSTAT"]
    path = cfg.data_dir / "registry_coverage.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    report["path"] = str(path)
    return report


def coverage(s: Session) -> dict:
    ms = list(s.scalars(select(Municipality).where(Municipality.active)))
    return {"imported": len(ms),
            "regions": dict(sorted(Counter(m.region or "-" for m in ms).items())),
            "fields": {f: sum(1 for m in ms if getattr(m, f)) for f in FIELDS}}
