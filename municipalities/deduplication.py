"""Store sightings as contacts: one row per inbox, many sources, manual work never overwritten."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .contact_extractor import Hit
from .department_classifier import RANK, UNIT, match_local
from .normalizer import norm
from .models import Contact, ContactDepartment, ContactSource, Department, Municipality, now

MAX_SOURCES = 8  # per contact: a footer address would otherwise collect every page
STRENGTH = {"line": 5, "near": 4, "heading": 3, "registry": 3, "email": 2, "page": 1}


def department(s: Session, m: Municipality, dtype: str, name: str | None = None, url: str | None = None) -> Department:
    d = next((d for d in m.departments if d.department_type == dtype), None)
    if d is None:
        d = Department(department_type=dtype)
        m.departments.append(d)
    if dtype not in ("UNKNOWN", "OTHER", "GENERAL") and not d.department_name_el and name and len(name) <= 150:
        d.department_name_el, d.website_url = name, url
    s.flush()
    return d


def group_hits(hits: list[Hit]) -> dict[tuple[str, str], list[Hit]]:
    """By inbox; a phone-only sighting whose number already belongs to an inbox is dropped."""
    with_mail = {h.phone for h in hits if h.email and h.phone}
    out: dict[tuple[str, str], list[Hit]] = defaultdict(list)
    for h in hits:
        if h.email:
            out[("email", h.email)].append(h)
        elif h.phone and h.phone not in with_mail:
            out[("phone", h.phone)].append(h)
    return out


def upsert(s: Session, m: Municipality, hits: list[Hit]) -> tuple[int, int, list[Contact]]:
    """(new, changed, all contacts seen). Running it again with the same input changes nothing."""
    created = changed = 0
    touched = []
    for (kind, value), group in group_hits(hits).items():
        hint = match_local(value) if kind == "email" else None  # protokollo@ is the protocol even if a page says less
        group.sort(key=lambda h: (h.dep.department != hint, -STRENGTH.get(h.dep.level, 0), RANK[h.dep.department]))
        by_mail = kind == "email"
        q = select(Contact).where(Contact.municipality_id == m.id)
        q = q.where(Contact.normalized_email == value) if by_mail else q.where(
            Contact.normalized_phone == value, Contact.normalized_email.is_(None))
        c = s.scalar(q)
        new = c is None
        if new:
            c = Contact(municipality=m, email=value if by_mail else None, normalized_email=value if by_mail else None,
                        normalized_phone=None if by_mail else value, manually_verified=False)
            s.add(c)
            created += 1
        c.last_seen_at = now()
        dirty = False
        if not c.manually_verified:
            dirty = _fill(s, m, c, group)
        dirty = _add_sources(c, group) or dirty
        changed += dirty and not new
        touched.append(c)
        s.flush()
    return created, changed, touched


def _fill(s: Session, m: Municipality, c: Contact, group: list[Hit]) -> bool:
    best = group[0]  # the sighting with the strongest evidence
    phone = next((h for h in group if h.phone), None)
    role = next((h.job_title for h in group if h.job_title and h.dep.department == best.dep.department), None)
    new = {"contact_type": "SEPARATE_ENTITY" if best.separate_entity else best.contact_type, "active": True}
    if phone:
        new.update(phone=phone.phone_raw, normalized_phone=phone.phone)
    new["job_title"] = role
    named = [h for h in group if h.person and h.dep.department not in ("GENERAL", "OTHER", "UNKNOWN")]
    # Published next to the address ("Πληροφορίες: ..."); the newest document wins.
    new["contact_name"] = max(named, key=lambda h: h.published or datetime.min).person if named else None
    dirty = False
    for k, v in new.items():
        if getattr(c, k) != v:
            setattr(c, k, v)
            dirty = True

    known = [h for h in group if h.dep.department not in ("UNKNOWN", "OTHER")] or group[:1]
    if best.separate_entity:  # a municipal company is not a department of the municipality
        known = [best]
    links = {l.department.department_type: l for l in c.department_links}
    if known[0].dep.department != "UNKNOWN" and "UNKNOWN" in links:
        c.department_links.remove(links.pop("UNKNOWN"))
        dirty = True
    now_known = {"OTHER" if best.separate_entity else h.dep.department for h in known}
    for t in [t for t in links if t not in now_known]:  # the latest search decides
        c.department_links.remove(links.pop(t))
        dirty = True
    for h in known:
        dtype = "OTHER" if best.separate_entity else h.dep.department
        link = links.get(dtype)
        if link is None:
            text = h.dep.evidence.split("|")[0].strip()
            name = text if h.dep.level in ("line", "near", "heading") and UNIT.search(norm(text)) else None
            d = department(s, m, dtype, name, h.source_url)
            link = links[dtype] = ContactDepartment(department=d, evidence_level=h.dep.level,
                                                    evidence_text=h.dep.evidence)
            c.department_links.append(link)
            dirty = True
        elif STRENGTH.get(h.dep.level, 0) > STRENGTH.get(link.evidence_level, 0):
            link.evidence_level, link.evidence_text = h.dep.level, h.dep.evidence
            dirty = True
    hint = match_local(c.normalized_email)
    top = min(links.values(), key=lambda l: (l.department.department_type != hint, -STRENGTH.get(l.evidence_level, 0), RANK[l.department.department_type]))
    if c.department is not top.department:
        c.department = top.department
        dirty = True
    return dirty


def _add_sources(c: Contact, group: list[Hit]) -> bool:
    have = {x.source_url: x for x in c.sources}
    dirty = False
    for h in group:
        old = have.get(h.source_url)
        if old is not None:
            if h.published and old.source_publication_date != h.published:
                old.source_publication_date = h.published
        elif len(have) < MAX_SOURCES or h.source_type == "REGISTRY":
            x = ContactSource(source_url=h.source_url, source_type=h.source_type, source_title=h.source_title[:300],
                              evidence_text=h.evidence, source_publication_date=h.published)
            have[h.source_url] = x
            c.sources.append(x)
            dirty = True
    return dirty


def duplicates(s: Session, column) -> list[tuple[str, int]]:
    """Values shared by several contacts: an e-mail across municipalities, or a phone used by several inboxes."""
    q = select(column, func.count()).where(column.is_not(None)).group_by(column)
    return [tuple(r) for r in s.execute(q.having(func.count() > 1).order_by(func.count().desc()))]
