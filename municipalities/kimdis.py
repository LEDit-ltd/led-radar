"""ΚΗΜΔΗΣ open-data API: invitation PDFs as a source of contacts, and procurement records with the authority's ΑΦΜ.

Only the published open-data endpoints are used, one request at a time and at least 3 s apart.
A record belongs to a municipality only when its 'organizationVatNumber' is the municipality's ΑΦΜ. The
suppliers in the same record (contractingMembersDataList) are never used to identify an authority.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from datetime import date, datetime, timedelta

import requests

from .config import Config
from .contact_extractor import Document, pdf_document
from .normalizer import fold

BASE = "https://cerpp.eprocurement.gov.gr/khmdhs-opendata/"
MIN_DELAY = 3.0
WINDOW = 90          # days per query
MAX_DOCUMENTS = 4    # invitation PDFs read per municipality
KINDS = ("request", "notice", "auction", "contract")
TOPIC = ("ΧΡΟΝΟΜΕΤΡ", "ΑΠΟΤΕΛΕΣΜΑΤΩΝ", "ΟΘΟΝ", "ΑΘΛΗΤΙΚ", "ΓΥΜΝΑΣΤΗΡ", "ΓΗΠΕΔ", "ΚΟΛΥΜΒΗΤΗΡ", "ΣΤΑΔΙ")
# Words sent when looking for the market's procurement in the whole country (substring search on the title).
MARKET_TERMS = ("χρονομετρ", "αποτελεσμ", "οθον", "γιγαντοοθ", "video wall", "LED")


class KimdisError(Exception):
    pass


class Kimdis:
    """Shared by all workers: the lock keeps the requests of three municipalities in one slow line."""

    def __init__(self, cfg: Config, stop: threading.Event | None = None, use_cache: bool = True):
        self.cfg, self.stop, self.use_cache = cfg, stop or threading.Event(), use_cache
        self.folder = cfg.cache_dir / "kimdis"
        self.lock, self.last, self.requests = threading.Lock(), 0.0, 0

    def _send(self, method: str, url: str, **kw) -> requests.Response:
        delay = 10.0
        with self.lock:
            for _ in range(5):
                if self.stop.wait(max(0.0, self.last + MIN_DELAY - time.monotonic())):
                    raise KimdisError("interrupted")
                try:
                    r = requests.request(method, url, timeout=(self.cfg.connect_timeout, 60), stream=True,
                                         headers={"User-Agent": self.cfg.user_agent}, **kw)
                except requests.RequestException as e:
                    r, why = None, type(e).__name__
                self.last = time.monotonic()
                self.requests += 1
                if r is not None and r.status_code != 429 and r.status_code < 500:
                    return r
                if r is not None:
                    why = f"HTTP {r.status_code}"
                    after = r.headers.get("Retry-After", "")
                    delay = max(delay, float(after) if after.isdigit() else 0)
                    r.close()
                if self.stop.wait(min(delay, 90)):
                    raise KimdisError("interrupted")
                delay *= 2
        raise KimdisError(why)

    def _cached(self, name: str, load) -> bytes:
        f = self.folder / name
        if self.use_cache and f.exists() and time.time() - f.stat().st_mtime < self.cfg.cache_days * 86400:
            return f.read_bytes()
        data = load()
        self.folder.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
        return data

    def search(self, kind: str, body: dict, max_pages: int = 3) -> list[dict]:
        rows: list[dict] = []
        for page in range(max_pages):
            def load(page=page) -> bytes:
                r = self._send("POST", f"{BASE}{kind}?page={page}", json=body)
                if r.status_code == 404:  # "nothing found"
                    return b'{"content": [], "last": true}'
                if r.status_code != 200:
                    raise KimdisError(f"HTTP {r.status_code}: {r.text[:120]}")
                json.loads(r.content)
                return r.content
            tag = hashlib.sha256(json.dumps([kind, page, body], sort_keys=True).encode()).hexdigest()[:24]
            d = json.loads(self._cached(f"{kind}_{tag}.json", load))
            rows += d.get("content") or []
            if d.get("last", True):
                break
        return [r for r in rows if not r.get("cancelled") and not r.get("revoked")]

    def attachment(self, ref: str) -> bytes:
        def load() -> bytes:
            r = self._send("GET", document_url(ref))
            if r.status_code != 200:
                raise KimdisError(f"HTTP {r.status_code}")
            data = b""
            for chunk in r.iter_content(65536):
                data += chunk
                if len(data) > self.cfg.max_pdf_bytes:
                    r.close()
                    raise KimdisError("PDF larger than the limit")
            if not data.startswith(b"%PDF"):
                raise KimdisError("the attachment is not a PDF")
            return data
        return self._cached(f"{ref}.pdf", load)


def document_url(ref: str) -> str:
    return f"{BASE}notice/attachment/{ref}"


def windows(count: int, today: date | None = None) -> list[dict]:
    end = today or date.today()
    out = []
    for _ in range(count):
        out.append({"dateFrom": str(end - timedelta(days=WINDOW - 1)), "dateTo": str(end)})
        end -= timedelta(days=WINDOW)
    return out


def value(d: dict | None) -> str:
    return (d or {}).get("value") or ""


def choose(notices: list[dict], limit: int = MAX_DOCUMENTS) -> list[dict]:
    """Sports / display work first, then invitations; different issuing departments before a second of the same."""
    def rank(n):
        title = fold(n.get("title") or "")
        return (not any(t in title for t in TOPIC), value(n.get("noticeType")) != "Πρόσκληση")
    ordered = sorted(sorted(notices, key=lambda n: n.get("submissionDate") or "", reverse=True), key=rank)
    seen, first, rest = set(), [], []
    for n in ordered:
        unit = fold(value((n.get("contractingData") or {}).get("unitsOperator")))
        (rest if unit in seen else first).append(n)
        seen.add(unit)
    return (first + rest)[:limit]


def municipal_documents(api: Kimdis, afm: str | None, key: str | None) -> tuple[list[Document], list[dict]]:
    """(texts of recent notices issued by this municipality, errors)."""
    if not (afm and key):
        return [], []
    errors: list[dict] = []
    notices: dict[str, dict] = {}
    for period in windows(2):
        if len(notices) >= MAX_DOCUMENTS:
            break
        try:
            for n in api.search("notice", {"organizations": [key], **period}, max_pages=1):
                if n.get("organizationVatNumber") == afm:  # the key alone is not proof
                    notices[n["referenceNumber"]] = n
        except KimdisError as e:
            errors.append({"url": BASE + "notice", "error": f"ΚΗΜΔΗΣ: {e}"})
    docs = []
    for n in choose(list(notices.values())):
        ref = n["referenceNumber"]
        try:
            d = pdf_document(api.attachment(ref), document_url(ref), f"ΚΗΜΔΗΣ {ref}: {n.get('title') or ''}",
                             parse_date(n.get("submissionDate")), api.cfg.max_pdf_pages)
            d.kind = "KIMDIS"
            docs.append(d)
            if not any(ln.text for ln in d.lines):
                errors.append({"url": document_url(ref), "error": "PDF: scanned document without text"})
        except Exception as e:  # damaged PDFs raise all kinds of errors
            errors.append({"url": document_url(ref), "error": f"PDF: {type(e).__name__}: {e}"[:200]})
    return docs, errors


def parse_date(text: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat((text or "")[:19])
    except ValueError:
        return None


def market_records(api: Kimdis, relevance, minimum: int, cpvs: list[str], periods: int = 2, log=print) -> list:
    """Requests, invitations / tenders, awards and contracts for displays, scoreboards and timing, nationwide."""
    from .procurement_matcher import kimdis_notice
    out = {}
    for kind in KINDS:
        rows: dict[str, dict] = {}
        for q in [{"cpvItems": cpvs}] + [{"title": t} for t in MARKET_TERMS]:
            for period in windows(periods):
                try:
                    for r in api.search(kind, {**q, **period}, max_pages=5):
                        rows[r["referenceNumber"]] = r
                except KimdisError as e:
                    log(f"  ΚΗΜΔΗΣ {kind} {list(q.values())[0] if 'title' in q else 'CPV'}: {e}")
        kept = 0
        for ref, r in rows.items():
            objs = r.get("objectDetailsList") or r.get("objectDetails") or []
            codes = [c.get("key", "") for o in objs for c in (o.get("cpvs") or [])]
            if relevance(r.get("title") or "", [o.get("shortDescription") or "" for o in objs], codes)[0] >= minimum:
                out[ref] = kimdis_notice(kind, r)
                kept += 1
        log(f"  ΚΗΜΔΗΣ {kind}: {len(rows)} εγγραφές, {kept} σχετικές")
    return list(out.values())
