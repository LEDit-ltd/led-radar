"""Contacts of the purchasing authority from official ΚΗΜΔΗΣ invitation documents (Phase 2, item 8).

Runs under the municipalities module's virtual environment, one municipality per call, in ONE process
(the module's ΚΗΜΔΗΣ client spaces requests 3 s apart per process; never run several of these at once):

    %LOCALAPPDATA%\\LEDitRadar\\venv-municipalities\\Scripts\\python.exe radar_v2/services/procurement_contacts.py 4705
    ... --ref 26PROC020460588            only these notices (repeatable)

Uses the module's own logic (imported, not modified): official_hosts() for the municipality's domains,
municipal_documents() (notices whose organizationVatNumber is the municipality's ΑΦΜ) and select_hits(),
which drops the «ΠΡΟΣ / οικονομικός φορέας» addressee block, suppliers and third parties.
The municipalities database is opened read-only. Output: JSON on stdout; nothing is written to any database.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from municipalities import contact_extractor as ce  # noqa: E402
from municipalities.config import Config  # noqa: E402
from municipalities.discovery import official_hosts, select_hits  # noqa: E402
from municipalities.email_validator import domain_relation  # noqa: E402
from municipalities.kimdis import Kimdis, document_url, municipal_documents, parse_date  # noqa: E402
from municipalities.models import Municipality  # noqa: E402

AUTHORITY_WORDS = ("ΠΛΗΡΟΦΟΡΙΕΣ", "ΤΗΛΕΦΩΝΟ", "ΤΜΗΜΑ ΠΡΟΜΗΘΕΙΩΝ", "ΔΙΕΥΘΥΝΣΗ ΟΙΚΟΝΟΜΙΚΩΝ", "ΠΡΩΤΟΚΟΛΛ",
                   "ΗΛΕΚΤΡΟΝΙΚΗ ΔΙΕΥΘΥΝΣΗ", "ΑΡΜΟΔΙΟΣ ΥΠΑΛΛΗΛΟΣ", "E-MAIL", "EMAIL")


def data_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LEDitRadar" / "radar_v2" / "kimdis"


def municipalities_db() -> Path:
    env = os.environ.get("LEDIT_MUNICIPALITIES_DB")
    return Path(env) if env else Path(os.environ.get("APPDATA", Path.home())) / "LEDitRadar" / "municipalities" / "municipalities.sqlite"


def ref_of(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1]


def reason(h: ce.Hit, hosts: set[str]) -> str:
    rel = domain_relation(h.email, hosts) if h.email else "NONE"
    if h.addressee:
        return "Αποδέκτης της πρόσκλησης («ΠΡΟΣ» / οικονομικός φορέας) — προμηθευτής"
    if h.external:
        return "Άλλος δημόσιος φορέας ή σύλλογος"
    if not h.email:
        return "Τηλέφωνο χωρίς email σε έγγραφο διαγωνισμού (π.χ. προσφέροντες, helpdesk)"
    if rel != "OFFICIAL":
        return f"Email εκτός domain του δήμου ({rel})"
    return "Απορρίφθηκε από τους κανόνες της μηχανής ανακάλυψης"


def run(official_code: str, refs: list[str], use_cache: bool = True, pdfs: list[str] | None = None) -> dict:
    cfg = Config(data_dir=data_dir())
    cfg.ensure_dirs()
    engine = create_engine(f"sqlite:///file:{municipalities_db().as_posix()}?mode=ro&uri=true")
    with Session(engine) as s:
        m = s.scalar(select(Municipality).where(Municipality.official_code == official_code))
        if m is None:
            raise SystemExit(json.dumps({"error": f"Άγνωστος κωδικός δήμου {official_code}"}, ensure_ascii=False))
        hosts = official_hosts(s, m)
        api = Kimdis(cfg, use_cache=use_cache)
        errors: list[dict] = []
        if pdfs:  # local copies of ΚΗΜΔΗΣ attachments (offline regression tests); file name = reference
            docs = []
            for p in map(Path, pdfs):
                d = ce.pdf_document(p.read_bytes(), document_url(p.stem), f"ΚΗΜΔΗΣ {p.stem}", None, cfg.max_pdf_pages)
                d.kind = "KIMDIS"
                docs.append(d)
        elif refs:
            docs = []
            for ref in refs:
                try:
                    d = ce.pdf_document(api.attachment(ref), document_url(ref), f"ΚΗΜΔΗΣ {ref}", None, cfg.max_pdf_pages)
                    d.kind = "KIMDIS"
                    docs.append(d)
                except Exception as e:  # noqa: BLE001 - damaged PDFs raise anything
                    errors.append({"url": document_url(ref), "error": f"{type(e).__name__}: {e}"[:200]})
        else:
            docs, errors = municipal_documents(api, m.afm, m.kimdis_key)
        kept, skipped = select_hits(docs, hosts)
        kept_ids = {(h.email, h.phone, h.source_url) for h in kept}
        all_hits = [h for d in docs for h in ce.extract(d)]
        rejected = [h for h in all_hits if (h.email, h.phone, h.source_url) not in kept_ids]
        out = {
            "official_code": m.official_code, "municipality": m.name_el, "afm": m.afm, "hosts": sorted(hosts),
            "documents": [{"reference": ref_of(d.url), "url": d.url, "title": d.title, "lines": len(d.lines)} for d in docs],
            "kept": [{"email": h.email, "phone": h.phone, "department_type": h.dep.department, "level": h.dep.level,
                      "evidence": (h.evidence or "")[:600], "source_url": h.source_url, "reference": ref_of(h.source_url),
                      "person": getattr(h, "person", None), "job_title": h.job_title, "contact_type": h.contact_type}
                     for h in kept],
            "rejected": [{"email": h.email, "phone": h.phone, "reason": reason(h, hosts), "source_url": h.source_url,
                          "reference": ref_of(h.source_url)} for h in rejected if h.email],
            "skipped": dict(skipped), "errors": errors,
        }
    engine.dispose()
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("official_code")
    ap.add_argument("--ref", action="append", default=[])
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--pdf", action="append", default=[], help="local ΚΗΜΔΗΣ attachment (no network)")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(run(a.official_code, a.ref, not a.no_cache, a.pdf), ensure_ascii=False))


if __name__ == "__main__":
    main()
