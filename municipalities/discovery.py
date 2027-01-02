"""Contact discovery: crawl -> extract -> filter -> store, one municipality at a time, resumable."""
from __future__ import annotations

import json
import logging
import threading
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import replace

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from . import contact_extractor as ce
from .config import Config
from .deduplication import upsert
from .department_classifier import Classification, classify, match_local
from .email_validator import FREEMAIL, MxChecker, domain_relation, validate
from .kimdis import Kimdis, municipal_documents
from .models import DiscoveryRun, Municipality, RegistrySource, Suppression, now
from .registry import KEDE_URL, bare_host, clean_url
from .website_crawler import CrawlResult, Fetcher, Interrupted, crawl, host_of

log = logging.getLogger("municipalities")
# Departments where an employee's own address is kept (for review); elsewhere it is not collected.
ROLES_WITH_PEOPLE = {"PROTOCOL", "PROCUREMENT", "SPORTS", "TECHNICAL_SERVICES", "SPORTS_FACILITIES",
                     "DEPUTY_MAYOR_SPORTS", "CULTURE_AND_SPORTS", "MAYOR_OFFICE"}


def official_sites(s: Session, m: Municipality) -> list[str]:
    """Websites given by the registries, the chosen one first."""
    urls = [m.website] + list(s.scalars(select(RegistrySource.value).where(
        RegistrySource.municipality_id == m.id, RegistrySource.field == "website").order_by(RegistrySource.id)))
    out: dict[str, str] = {}
    for u in map(clean_url, urls):
        if u:
            out.setdefault(bare_host(u), u)
    if (mail := mail_domain(s, m)) and mail not in out:  # some directories still show a retired site
        out[mail] = f"https://{mail}"
    return list(out.values())


def mail_domain(s: Session, m: Municipality) -> str | None:
    """Domain of the ΚΕΔΕ address, unless it is a mail provider or shared with another municipality."""
    mail = (m.general_email or "").rsplit("@", 1)[-1].lower()
    if not mail or mail in FREEMAIL or s.scalar(select(func.count()).select_from(Municipality).where(
            func.lower(Municipality.general_email).endswith("@" + mail))) != 1:
        return None
    return mail


def official_hosts(s: Session, m: Municipality) -> set[str]:
    """Domains of the municipality: its websites and the domain of its address in the ΚΕΔΕ directory."""
    return {bare_host(u) for u in official_sites(s, m)}


def registry_hits(m: Municipality) -> list[ce.Hit]:
    """The general address of the ΚΕΔΕ directory, as an independent confirmation."""
    row = next((r for r in m.registry_sources if r.field == "general_email" and r.source == "KEDE"), None)
    if row is None or not row.value:
        return []
    text = f"Κατάλογος δήμων ΚΕΔΕ: {m.name_el}"
    dep = Classification(match_local(row.value) or "GENERAL", "registry", text)
    return [ce.Hit(row.value, m.general_phone, m.general_phone, dep, KEDE_URL, "REGISTRY", "ΚΕΔΕ - Δήμοι", text,
                   None, None, ce.contact_type(row.value))]


def documents(res: CrawlResult, cfg: Config) -> list[ce.Document]:
    docs = [ce.html_document(p.content, p.url, p.published) for p in res.pages]
    for p, text in res.pdfs:
        try:
            docs.append(ce.pdf_document(p.content, p.url, text, p.published, cfg.max_pdf_pages))
        except Exception as e:  # damaged PDFs raise all kinds of errors
            res.errors.append({"url": p.url, "error": f"PDF: {type(e).__name__}: {e}"[:200]})
    return docs


def select_hits(docs: list[ce.Document], hosts: set[str]) -> tuple[list[ce.Hit], Counter]:
    """Drop what is not a municipal contact and correct what the page layout distorts."""
    skipped: Counter = Counter()
    hits = [h for d in docs for h in ce.extract(d)]
    pages = sum(d.kind == "HTML" for d in docs)
    on_pages: dict[str, set] = defaultdict(set)
    for h in hits:
        if h.source_type == "HTML":
            on_pages[h.email or h.phone].add(h.source_url)
    out = []
    for h in hits:
        # In a header/footer, the headings and title around the address are those of an unrelated page.
        boilerplate = len(on_pages[h.email or h.phone]) >= max(4, 0.4 * pages)
        if boilerplate and (h.dep.level in ("heading", "page", "email") or (
                h.dep.level == "near" and h.dep.department not in ("PROTOCOL", "GENERAL"))):
            dep = classify({}, h.email)
            if dep.department == "UNKNOWN":
                dep = Classification("GENERAL", "page", "Εμφανίζεται στις περισσότερες σελίδες του ιστότοπου")
            h = replace(h, dep=dep, separate_entity=False)
        if not h.email and (h.phone or "").startswith("+3069"):
            skipped["mobile phone without address"] += 1  # somebody's own number
            continue
        in_document = h.source_type in ("PDF", "KIMDIS")
        if not h.email and h.source_type == "KIMDIS":  # bidders, helpdesks, other authorities...
            continue
        if h.external and (not h.email or domain_relation(h.email, hosts) != "OFFICIAL"):
            skipped["other public body or club"] += 1
            continue
        if h.email:
            rel = domain_relation(h.email, hosts)
            if h.addressee and rel != "OFFICIAL":
                skipped["supplier"] += 1  # the company an invitation is addressed to
                continue
            if h.source_type == "KIMDIS" and rel != "OFFICIAL":  # suppliers, ΕΣΗΔΗΣ helpdesk, review bodies
                skipped["third party in a tender document"] += 1
                continue
            strong = h.dep.level in ("line", "near") and h.dep.department not in ("OTHER", "UNKNOWN")
            if rel == "OTHER" or (rel == "FREEMAIL" and (not strong or in_document)):
                skipped["external address"] += 1  # suppliers, web designers, associations...
                continue
            if h.contact_type == "INDIVIDUAL" and h.dep.department not in ROLES_WITH_PEOPLE:
                skipped["personal address"] += 1
                continue
        out.append(h)
    return out, skipped


def retire_unseen(m: Municipality, seen: list) -> None:
    """After a completed search, contacts it no longer finds are kept but hidden. Work done by a person stays."""
    ids = {c.id for c in seen}
    for c in m.contacts:
        if c.id not in ids and not c.manually_verified and not c.do_not_contact:
            c.active = False


def discover_one(cfg: Config, make: sessionmaker, fetcher: Fetcher, mx: MxChecker, mid: int, progress=None,
                 kimdis: Kimdis | None = None) -> dict:
    with make() as s:
        m = s.get(Municipality, mid)
        name, sites, hosts = m.name_el, official_sites(s, m), official_hosts(s, m)
        run = DiscoveryRun(municipality_id=mid)
        m.discovery_status = "RUNNING"
        s.add(run)
        s.commit()
        run_id, afm, key = run.id, m.afm, m.kimdis_key

    def accept_redirect(url: str) -> bool:
        """A registry address may forward to the municipality's new site: *.gov.gr is reserved for public bodies."""
        h = host_of(url)
        return h in hosts or h.endswith(".gov.gr") or (
            h.endswith(".gr") and h.split(".")[0] in {o.split(".")[0] for o in hosts})

    result = {"name": name, "status": "FAILED", "pages": 0, "pdfs": 0, "kimdis": 0, "found": 0, "new": 0, "updated": 0,
              "errors": [], "skipped": {}, "protected": 0}
    try:
        if sites:
            res = crawl(cfg, fetcher, sites, accept_redirect, progress)
        else:
            res = CrawlResult(errors=[{"url": "", "error": "no official website in the registries"}])
        docs = documents(res, cfg)
        invitations, problems = municipal_documents(kimdis, afm, key) if kimdis else ([], [])
        docs += invitations
        res.errors += problems
        if fetcher.stop.is_set():
            raise Interrupted
        all_hosts = hosts | ({host_of(res.homepage)} if res.homepage else set())
        hits, skipped = select_hits(docs, all_hosts)
        status = "FAILED" if not res.homepage and not invitations else "PARTIAL" if res.errors else "COMPLETED"
        protected = sum(d.protected_emails for d in docs)
        if protected:
            res.errors.append({"url": res.homepage or "", "error": f"INFO: {protected} addresses are hidden by an "
                                                                   "anti-harvesting script and were not decoded"})
        with make() as s:
            m = s.get(Municipality, mid)
            if res.homepage and host_of(res.homepage) not in hosts:  # where the official address forwards to
                m.registry_sources.append(RegistrySource(field="website", source="REDIRECT", value=res.homepage,
                                                         source_url=sites[0]))
            new, updated, contacts = upsert(s, m, hits + registry_hits(m))
            if status != "FAILED":
                retire_unseen(m, contacts)
            blocked = set(s.scalars(select(Suppression.normalized_email)))
            for c in contacts:
                validate(c, all_hosts, mx, blocked, cfg.stale_days)
            m.discovery_status, m.last_checked_at = status, now()
            run = s.get(DiscoveryRun, run_id)
            run.completed_at, run.status, run.pages_scanned = now(), status, len(res.pages) + len(res.pdfs) + len(invitations)
            run.contacts_found, run.contacts_updated, run.errors = len(contacts), updated, len(res.errors)
            run.error_details = json.dumps(res.errors, ensure_ascii=False) if res.errors else None
            s.commit()
        result.update(status=status, pages=len(res.pages), pdfs=len(res.pdfs), kimdis=len(invitations), found=len(contacts), new=new,
                      updated=updated, errors=res.errors, skipped=dict(skipped), protected=protected)
    except Interrupted:
        _close(make, mid, run_id, "INTERRUPTED", "QUEUED", "interrupted by the user")
        result["status"] = "INTERRUPTED"
    except Exception as e:  # one broken site must not stop the others
        log.exception("%s failed", name)
        err = f"{type(e).__name__}: {e}"
        _close(make, mid, run_id, "FAILED", "FAILED", err)
        result["errors"] = [{"url": "", "error": err}]
    log.info("%s: %s", name, json.dumps({k: v for k, v in result.items() if k != "name"}, ensure_ascii=False))
    return result


def _close(make, mid: int, run_id: int, run_status: str, m_status: str, error: str) -> None:
    with make() as s:
        run, m = s.get(DiscoveryRun, run_id), s.get(Municipality, mid)
        run.status, run.completed_at, run.errors = run_status, now(), 1
        run.error_details = json.dumps([{"url": "", "error": error}], ensure_ascii=False)
        m.discovery_status = m_status
        s.commit()


def queue(s: Session, ids: list[int]) -> None:
    """Remember the job, so that --resume can finish it after a crash or Ctrl+C."""
    for m in s.scalars(select(Municipality).where(Municipality.id.in_(ids))):
        m.discovery_status = "QUEUED"
    s.commit()


def pending(s: Session) -> list[int]:
    return list(s.scalars(select(Municipality.id).where(Municipality.discovery_status.in_(("QUEUED", "RUNNING")))
                          .order_by(Municipality.id)))


def run_all(cfg: Config, make: sessionmaker, ids: list[int], report, use_cache: bool = True,
            stop: threading.Event | None = None) -> list[dict]:
    """At most cfg.concurrency municipalities at once. report(done, total, result) after each one."""
    with make() as s:
        for r in s.scalars(select(DiscoveryRun).where(DiscoveryRun.status == "RUNNING",  # left open by a crash
                                                      DiscoveryRun.municipality_id.in_(ids))):
            r.status, r.completed_at = "INTERRUPTED", now()
        queue(s, ids)
    stop = stop or threading.Event()
    fetcher, mx, results = Fetcher(cfg, stop, use_cache), MxChecker(cfg), []
    kimdis = Kimdis(cfg, stop, use_cache)
    todo, active = list(ids), set()
    with ThreadPoolExecutor(cfg.concurrency) as pool:
        while active or (todo and not stop.is_set()):
            try:
                while todo and len(active) < cfg.concurrency and not stop.is_set():
                    active.add(pool.submit(discover_one, cfg, make, fetcher, mx, todo.pop(0), None, kimdis))
                done, active = wait(active, timeout=1, return_when=FIRST_COMPLETED)
                for f in done:
                    results.append(f.result())
                    report(len(results), len(ids), results[-1])
            except KeyboardInterrupt:  # let the workers stop cleanly; the rest stays queued
                stop.set()
    return results
