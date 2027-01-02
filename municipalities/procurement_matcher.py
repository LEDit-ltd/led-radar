"""Connect municipalities with the Radar's tenders and awards. The feeds are only read, never changed.

WARNING: in competitors.json 'afm' is the SUPPLIER. Only fields that explicitly describe the purchasing
authority (authority_afm, org_uid, ...) are used as identifiers. Today's feeds have none, so they match by name;
records read directly from ΚΗΜΔΗΣ carry the authority's ΑΦΜ ('organizationVatNumber').

One purchase appears many times (approved request, invitation, award, contract; in ΚΗΜΔΗΣ, Διαύγεια and TED).
Each record keeps its own stage, and all of them share a procurement_group, so that it is counted once.
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

import requests
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import LIVE_FEED_URL, Config
from .models import PROCUREMENT_STAGES, Municipality, MunicipalityAlias, ProcurementLink
from .normalizer import looks_like_municipality, municipality_key, norm

FUZZY_MIN = 0.85


@dataclass
class Notice:
    key: str              # unique: SOURCE:reference
    source: str
    reference: str
    authority: str        # purchasing authority, as written
    region: str = ""
    authority_afm: str | None = None
    diavgeia_uid: str | None = None
    kimdis_key: str | None = None
    # for the export
    date: str = ""
    title: str = ""
    amount: float | None = None
    supplier: str = ""
    url: str = ""
    stage: str = "TENDER_NOTICE"
    refs: set = field(default_factory=set)  # other codes (ΑΔΑΜ, ΑΔΑ) of the same purchase


def notice_stage(kind: str) -> str:
    """From the notice type: a 'Πρόσκληση' goes to chosen suppliers, a 'Διακήρυξη' / 'Προκήρυξη' is an open tender."""
    return "INVITATION" if "ΠΡΟΣΚΛΗΣΗ" in norm(kind).split() else "TENDER_NOTICE"


def diavgeia_stage(kind: str, subject: str) -> str:
    text = norm(f"{kind} {subject}")
    if "ΑΝΑΛΗΨΗ" in text or "ΑΝΑΛΗΨΗΣ" in text or "ΕΓΚΡΙΣΗ ΔΑΠΑΝΗΣ" in text and "ΑΝΑΘΕΣΗ" not in text:
        return "BUDGET_APPROVAL"
    return "CONTRACT" if norm(kind).startswith("ΣΥΜΒΑΣΗ") else "AWARD"


def kimdis_notice(kind: str, r: dict) -> Notice:
    """A record of the open-data API. kind = request / notice / auction / contract."""
    ref, org = r["referenceNumber"], r.get("organization") or {}
    members = ((r.get("contractingDataDetails") or {}).get("contractingMembersDataList")) or []
    refs = {x.get("code") for k in ("approvedRequests", "approvedRequestsList") for x in (r.get(k) or [])}
    for k in ("auctionRefNo", "noticeRefNo", "ada", "relatedNoticeADAM", "previousRequestReferenceNumber"):
        refs.update(v if isinstance(v := r.get(k), list) else [v])  # one code or a list of codes
    refs |= {v for v in (r.get("contractRelatedADA") or {}).values() if isinstance(v, str)}
    stage = {"request": "BUDGET_APPROVAL", "auction": "AWARD", "contract": "CONTRACT"}.get(kind) or \
        notice_stage((r.get("noticeType") or {}).get("value") or "")
    return Notice(f"ΚΗΜΔΗΣ:{ref}", "ΚΗΜΔΗΣ", ref, org.get("value") or "", (r.get("nutsCode") or {}).get("value") or "",
                  r.get("organizationVatNumber"), None, org.get("key"), (r.get("submissionDate") or "")[:10],
                  " ".join((r.get("title") or "").split()), r.get("totalCostWithoutVAT"),
                  ", ".join(m.get("name") or "" for m in members),
                  f"https://cerpp.eprocurement.gov.gr/khmdhs-opendata/{kind}/attachment/{ref}", stage,
                  {x for x in refs if x})


def load_notices(feeds: Path) -> list[Notice]:
    out: dict[str, Notice] = {}
    t = json.loads((feeds / "tenders.json").read_text(encoding="utf-8"))
    for x in t.get("tenders", []) + t.get("recent", []):
        out[x["id"]] = Notice(x["id"], x["source"], x["ref"], x.get("authority") or "", x.get("region") or "",
                              x.get("authority_afm"), x.get("org_uid"), x.get("kimdis_key"),
                              (x.get("published") or "")[:10], x.get("title") or "", x.get("budget"), "",
                              x.get("url") or "", notice_stage(x.get("procedure") or ""))
    c = json.loads((feeds / "competitors.json").read_text(encoding="utf-8"))
    for x in c.get("awards", []):
        key = f"ΔΙΑΥΓΕΙΑ:{x['ada']}"
        if key in out:  # consortium: the same decision once per supplier
            out[key].supplier += f", {x.get('company') or ''}"
            out[key].amount = (out[key].amount or 0) + (x.get("amount") or 0)
            continue
        out[key] = Notice(key, "ΔΙΑΥΓΕΙΑ", x["ada"], x.get("org") or "", "", x.get("authority_afm"), x.get("org_uid"),
                          None, x.get("date") or "", x.get("subject") or "", x.get("amount"), x.get("company") or "",
                          x.get("url") or "", diavgeia_stage(x.get("type") or "", x.get("subject") or ""))
    return list(out.values())


def download_live(cfg: Config) -> Path:
    """Copy of the published feeds in the data folder (the files in docs/ may be older)."""
    folder = cfg.data_dir / "feeds"
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("tenders.json", "competitors.json"):
        r = requests.get(LIVE_FEED_URL + name, headers={"User-Agent": cfg.user_agent}, timeout=(10, 60))
        r.raise_for_status()
        json.loads(r.content)
        (folder / name).write_bytes(r.content)
    return folder


class Matcher:
    def __init__(self, s: Session):
        self.all = list(s.scalars(select(Municipality)))
        by_id = {m.id: m for m in self.all}
        self.ids = {f: {getattr(m, f): m for m in self.all if getattr(m, f)}
                    for f in ("afm", "diavgeia_uid", "kimdis_key")}
        self.aliases: dict[str, set[int]] = defaultdict(set)
        for a in s.scalars(select(MunicipalityAlias).where(MunicipalityAlias.verified)):
            self.aliases[a.alias].add(a.municipality_id)
        self.names: dict[str, set[int]] = defaultdict(set)
        for m in self.all:
            self.names[m.normalized_name].add(m.id)
        self.by_id = by_id

    def match(self, n: Notice) -> list[tuple[Municipality, str, int, str]]:
        """[(municipality, method, confidence, review status)]. Several rows = ambiguous, all for review."""
        for value, fld, method in ((n.authority_afm, "afm", "AFM"), (n.diavgeia_uid, "diavgeia_uid", "DIAVGEIA_UID"),
                                   (n.kimdis_key, "kimdis_key", "KIMDIS_KEY")):
            if value and (m := self.ids[fld].get(str(value))):
                return [(m, method, 100, "CONFIRMED")]
        if not looks_like_municipality(n.authority):  # ΔΕΥΑ, municipal companies, ministries...
            return []
        key = municipality_key(n.authority)
        ids = self.aliases.get(key, set()) | self.names.get(key, set())
        if not ids:  # the name followed by the region: 'ΔΗΜΟΣ ΗΡΑΚΛΕΙΟΥ ΚΡΗΤΗΣ'
            ids = {m.id for m in self.all if key in (f"{m.normalized_name} {norm(m.region or '')}",
                                                     f"{m.normalized_name} {norm(m.regional_unit or '')}")}
        method, points = ("NAME", 90) if key in self.names else ("ALIAS", 95)
        if len(ids) > 1:  # e.g. Ηρακλείου in Attica and in Crete
            where = norm(f"{n.region} {n.authority}")
            hit = [i for i in ids if any(w[:6] in where for f in (self.by_id[i].region, self.by_id[i].regional_unit)
                                         for w in norm(f).split() if len(w) > 4 and w not in key)]
            if len(hit) != 1:
                return [(self.by_id[i], method, 50, "NEEDS_REVIEW") for i in sorted(ids)]
            ids = set(hit)
        if ids:
            return [(self.by_id[ids.pop()], method, points, "CONFIRMED")]
        best = sorted(((SequenceMatcher(None, key, k).ratio(), i) for k, v in self.names.items() for i in v), reverse=True)
        if best and best[0][0] >= FUZZY_MIN:
            return [(self.by_id[best[0][1]], "FUZZY", int(best[0][0] * 70), "NEEDS_REVIEW")]
        return []


def group_links(links: list[ProcurementLink], refs: dict[str, set]) -> None:
    """Give the records of one purchase the same procurement_group: by cross-reference, else same title and buyer."""
    parent: dict[str, str] = {}

    def root(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def join(a: str, b: str) -> None:
        a, b = sorted((root(a), root(b)))
        parent[b] = a

    for l in links:
        me = f"{l.municipality_id}|{l.external_reference}"
        root(me)
        for r in refs.get(l.external_record_key, ()):
            join(me, f"{l.municipality_id}|{r}")
        if l.procurement_group and l.external_record_key not in refs:  # stored earlier, not in today's input
            join(me, l.procurement_group)
        title = norm(l.title or "")
        year = (l.event_date or "")[:4]
        if len(title) >= 25:  # short titles ("ΠΡΟΜΗΘΕΙΑ ΟΘΟΝΩΝ") repeat for different purchases
            join(me, f"{l.municipality_id}|~{title}|{year}")
    for l in links:
        l.procurement_group = root(f"{l.municipality_id}|{l.external_reference}")[:120]


def match_all(s: Session, notices: list[Notice]) -> dict:
    """Store links. Decisions already made by a person (CONFIRMED/REJECTED) are left alone."""
    matcher = Matcher(s)
    have = {(l.municipality_id, l.external_record_key): l for l in s.scalars(select(ProcurementLink))}
    stats = {"notices": len(notices), "municipal": 0, "confirmed": 0, "review": 0, "new_links": 0, "unmatched": []}
    for n in notices:
        found = matcher.match(n)
        if looks_like_municipality(n.authority):
            stats["municipal"] += 1
            if not found:
                stats["unmatched"].append(n.authority)
        for m, method, points, status in found:
            stats["confirmed" if status == "CONFIRMED" else "review"] += 1
            link = have.get((m.id, n.key))
            if link is None:
                link = ProcurementLink(municipality_id=m.id, source=n.source, external_reference=n.reference,
                                       external_record_key=n.key, match_method=method, confidence_score=points,
                                       review_status=status)
                s.add(link)
                have[(m.id, n.key)] = link
                stats["new_links"] += 1
            elif link.review_status == "NEEDS_REVIEW":
                link.match_method, link.confidence_score, link.review_status = method, points, status
            link.stage, link.event_date, link.title, link.url = n.stage, n.date, n.title, n.url
            link.amount, link.supplier = n.amount, n.supplier
            if points == 100 and link.review_status == "CONFIRMED":
                link.match_method, link.confidence_score = method, points
    s.flush()
    group_links(list(have.values()), {n.key: n.refs for n in notices})
    active = [l for l in have.values() if l.review_status != "REJECTED"]
    stats["links"] = len(active)
    stats["procurements"] = len({l.procurement_group for l in active})
    stats["stages"] = {x: sum(l.stage == x for l in active) for x in PROCUREMENT_STAGES}
    s.commit()
    return stats
