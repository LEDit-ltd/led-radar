"""Validation status and confidence score. No mailbox is ever probed and no message is sent.

Score (0-100) = sum of:
  source        30  published on the municipality's official website   (20: official directory, e.g. ΚΕΔΕ)
  department    20 / 16 / 14 / 6 / 8   named on the same line / lines above / heading / only in the address / page title
                (0 when the department is UNKNOWN)
  association   15 / 10 / 6   address on the same line as the department / just below / under its heading
  syntax         5  valid address (for a phone-only contact: valid Greek number)
  domain        10  official municipal domain   (8: *.gov.gr, 0: anything else)
  mx             5  the domain has mail servers - this does NOT prove that the mailbox exists
  fresh          5  source dated within the last 18 months
  confirmations  5  seen on 2+ official pages, +5 also in an independent official directory
Below 50, or with a REVIEW reason, the contact goes to manual review.
"""
from __future__ import annotations

import json
import threading
from datetime import timedelta
from pathlib import Path

from email_validator import EmailNotValidError, validate_email

from .config import Config
from .models import Contact, now
from .normalizer import normalize_phone

DEPARTMENT_POINTS = {"line": 20, "near": 16, "heading": 14, "page": 8, "email": 6, "registry": 14}
ASSOCIATION_POINTS = {"line": 15, "near": 10, "heading": 6}
REVIEW_BELOW = 50
FRESH_DAYS = 548
FREEMAIL = {"gmail.com", "yahoo.gr", "yahoo.com", "hotmail.com", "hotmail.gr", "outlook.com", "otenet.gr", "windowslive.com",
            "forthnet.gr", "hol.gr", "live.com", "icloud.com", "msn.com", "1stoixeio.gr", "tellas.gr", "ath.forthnet.gr"}


class MxChecker:
    """True / False / None (= DNS did not answer), remembered on disk."""
    def __init__(self, cfg: Config, network: bool = True):
        self.path: Path = cfg.data_dir / "mx_cache.json"
        self.network = network and cfg.check_mx
        self.lock = threading.Lock()
        try:
            self.known = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.known = {}

    def __call__(self, domain: str) -> bool | None:
        if domain in self.known or not self.network:
            return self.known.get(domain)
        import dns.exception
        import dns.resolver
        try:
            r = dns.resolver.Resolver()
            r.lifetime = 6
            ok = any(str(x.exchange) != "." for x in r.resolve(domain, "MX"))
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            ok = False
        except (dns.exception.DNSException, OSError):
            return None
        with self.lock:
            self.known[domain] = ok
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.known, indent=0, sort_keys=True), encoding="utf-8")
        return ok


def syntax_ok(email: str | None) -> bool:
    try:
        validate_email(email or "", check_deliverability=False)
        return True
    except EmailNotValidError:
        return False


def domain_relation(email: str | None, hosts: set[str]) -> str:
    """OFFICIAL (same site), GOV (*.gov.gr), FREEMAIL or OTHER."""
    d = (email or "").rsplit("@", 1)[-1]
    if any(d == h or d.endswith("." + h) or h.endswith("." + d) for h in hosts) and d not in FREEMAIL | {"gov.gr"}:
        return "OFFICIAL"
    if d.endswith(".gov.gr"):
        return "GOV"
    return "FREEMAIL" if d in FREEMAIL else "OTHER"


# The municipality's own site, or a document it issued itself (ΚΗΜΔΗΣ notice with its ΑΦΜ).
OFFICIAL_SOURCES = ("HTML", "PDF", "KIMDIS")


def score(c: Contact, hosts: set[str], mx: bool | None) -> dict[str, int]:
    """The points per factor; their sum is the confidence score."""
    web = [s for s in c.sources if s.source_type in OFFICIAL_SOURCES]
    registry = [s for s in c.sources if s.source_type == "REGISTRY"]
    links = [l for l in c.department_links if l.department.department_type != "UNKNOWN"]
    levels = [l.evidence_level for l in links]
    dates = [s.source_publication_date for s in c.sources if s.source_publication_date]
    rel = domain_relation(c.normalized_email, hosts) if c.normalized_email else ""
    return {
        "source": 30 if web else 20 if registry else 0,
        "department": max((DEPARTMENT_POINTS.get(x, 0) for x in levels), default=0),
        "association": max((ASSOCIATION_POINTS.get(x, 0) for x in levels), default=0),
        "syntax": 5 if (syntax_ok(c.normalized_email) if c.normalized_email else c.normalized_phone) else 0,
        "domain": {"OFFICIAL": 10, "GOV": 8}.get(rel, 0),
        "mx": 5 if mx else 0,
        "fresh": 5 if dates and max(dates) >= now() - timedelta(days=FRESH_DAYS) else 0,
        "confirmations": (5 if len(web) >= 2 else 0) + (5 if web and registry else 0),
    }


def review_reasons(c: Contact, hosts: set[str]) -> list[str]:
    out = []
    if c.normalized_email and domain_relation(c.normalized_email, hosts) in ("FREEMAIL", "OTHER"):
        out.append("εξωτερικό domain")
    if c.contact_type == "INDIVIDUAL":
        out.append("προσωπική διεύθυνση υπαλλήλου")
    if c.contact_type == "SEPARATE_ENTITY":
        out.append("πιθανό ξεχωριστό νομικό πρόσωπο")
    if c.confidence_score < REVIEW_BELOW:
        out.append("χαμηλή βεβαιότητα")
    if all(l.department.department_type == "UNKNOWN" for l in c.department_links):
        out.append("άγνωστο τμήμα")
    return out


def validate(c: Contact, hosts: set[str], mx_check, suppressed: set[str], stale_days: int = 180) -> bool:
    """Set status and score. A manually verified contact keeps its own (only suppression applies). True if changed."""
    before = (c.verification_status, c.confidence_score, c.do_not_contact)
    if c.normalized_email and c.normalized_email in suppressed:
        c.verification_status, c.do_not_contact = "SUPPRESSED", True
    elif c.manually_verified:
        c.verification_status = "MANUALLY_VERIFIED"
    else:
        email = c.normalized_email
        ok = syntax_ok(email) if email else normalize_phone(c.normalized_phone) is not None
        mx = mx_check(email.rsplit("@", 1)[1]) if email and ok else None
        c.confidence_score = min(100, sum(score(c, hosts, mx).values()))
        official = any(s.source_type in OFFICIAL_SOURCES for s in c.sources)
        if not ok or mx is False:
            c.verification_status = "INVALID"
        elif c.last_seen_at < now() - timedelta(days=stale_days):
            c.verification_status = "STALE"
        elif review_reasons(c, hosts):
            c.verification_status = "NEEDS_REVIEW"
        elif official:
            c.verification_status = "OFFICIAL_SOURCE_CONFIRMED"
        elif mx:
            c.verification_status = "DOMAIN_VALID"
        else:
            c.verification_status = "SYNTAX_VALID"
    return before != (c.verification_status, c.confidence_score, c.do_not_contact)
