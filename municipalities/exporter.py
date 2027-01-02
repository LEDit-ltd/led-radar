"""Excel export and the statistics shown in it (and by 'cli stats')."""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import phonenumbers
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .deduplication import STRENGTH, duplicates
from .email_validator import MxChecker, review_reasons, score
from .models import (PRIORITY_TYPES, PROCUREMENT_STAGES, Contact, ContactDepartment, DiscoveryRun, Municipality, ProcurementLink,
                     RegistrySource)
from .registry import bare_host, clean_url

FILENAME = "LEDit_Municipalities_Database.xlsx"
MISSING = "— λείπει —"
UNCHECKED = "Δεν αναζητήθηκε ακόμη"
SEARCHED, SEARCH_FAILED = "Η αναζήτηση ολοκληρώθηκε", "Η αναζήτηση απέτυχε"
FOUND, LACKS, REVIEW = "Βρέθηκε επαφή", "Λείπει επαφή", "Θέλει χειροκίνητο έλεγχο"
# The departments the outreach needs, most useful first.
TARGETS = ("PROTOCOL", "PROCUREMENT", "SPORTS", "TECHNICAL_SERVICES", "DEPUTY_MAYOR_SPORTS", "FINANCIAL_SERVICES",
           "SPORTS_FACILITIES", "MAYOR_OFFICE")
STAGE_EL = {"BUDGET_APPROVAL": "Έγκριση δαπάνης / αίτημα", "INVITATION": "Πρόσκληση", "TENDER_NOTICE": "Διαγωνισμός",
            "AWARD": "Ανάθεση", "CONTRACT": "Σύμβαση"}
DEP_EL = {"PROTOCOL": "Πρωτόκολλο", "PROCUREMENT": "Προμήθειες", "TECHNICAL_SERVICES": "Τεχνική Υπηρεσία",
          "SPORTS": "Αθλητισμός", "SPORTS_FACILITIES": "Αθλητικές Εγκαταστάσεις",
          "DEPUTY_MAYOR_SPORTS": "Αντιδήμαρχος Αθλητισμού", "MAYOR_OFFICE": "Γραφείο Δημάρχου",
          "FINANCIAL_SERVICES": "Οικονομικές Υπηρεσίες", "ADMINISTRATION": "Διοικητικές Υπηρεσίες",
          "EDUCATION": "Παιδεία", "CULTURE_AND_SPORTS": "Πολιτισμός & Αθλητισμός", "GENERAL": "Γενική επικοινωνία",
          "OTHER": "Άλλο", "UNKNOWN": "Άγνωστο"}
STATUS_EL = {"DISCOVERED": "Βρέθηκε", "SYNTAX_VALID": "Έγκυρη μορφή", "DOMAIN_VALID": "Έγκυρο domain",
             "OFFICIAL_SOURCE_CONFIRMED": "Από επίσημη πηγή", "MANUALLY_VERIFIED": "Επαληθευμένο χειροκίνητα",
             "NEEDS_REVIEW": "Θέλει έλεγχο", "INVALID": "Άκυρο", "STALE": "Παλιό", "SUPPRESSED": "Αποκλεισμένο"}
TYPE_EL = {"INSTITUTIONAL": "Υπηρεσιακό", "INDIVIDUAL": "Προσωπικό υπαλλήλου", "UNKNOWN": "Άγνωστο",
           "SEPARATE_ENTITY": "Ξεχωριστό νομικό πρόσωπο"}
METHOD_EL = {"AFM": "ΑΦΜ φορέα", "DIAVGEIA_UID": "UID Διαύγειας", "KIMDIS_KEY": "Κωδικός ΚΗΜΔΗΣ", "NAME": "Όνομα",
             "ALIAS": "Επίσημο όνομα", "FUZZY": "Παρόμοιο όνομα"}
FIELD_EL = {"official_code": "Κωδικός ΕΛΣΤΑΤ", "name_el": "Όνομα", "region": "Περιφέρεια",
            "regional_unit": "Περιφερειακή Ενότητα", "afm": "ΑΦΜ", "diavgeia_uid": "UID Διαύγειας",
            "kimdis_key": "Κωδικός ΚΗΜΔΗΣ", "website": "Ιστοσελίδα", "postal_address": "Διεύθυνση", "postal_code": "ΤΚ",
            "general_phone": "Γενικό τηλέφωνο", "general_email": "Γενικό email"}
CONFIRMED = ("OFFICIAL_SOURCE_CONFIRMED", "MANUALLY_VERIFIED")
UNUSABLE = ("INVALID", "SUPPRESSED")


def safe(v):
    """Text that Excel would run as a formula is neutralised with an apostrophe."""
    if isinstance(v, str):
        v = ILLEGAL_CHARACTERS_RE.sub("", v)[:32000]
        if v.lstrip().startswith(("=", "+", "-", "@")) or v[:1] in ("\t", "\r", "\n"):
            return "'" + v
    return v


def phone_text(c) -> str:
    try:
        return phonenumbers.format_number(phonenumbers.parse(c or "", "GR"), phonenumbers.PhoneNumberFormat.NATIONAL)
    except phonenumbers.NumberParseException:
        return ""


@dataclass
class Data:
    """Everything the export and the statistics need, loaded once."""
    munis: list[Municipality]
    contacts: list[Contact]
    primary: dict[tuple[int, str], Contact]
    hosts: dict[int, set[str]]


def search_state(m: Municipality) -> str:
    if m.discovery_status in ("COMPLETED", "PARTIAL"):
        return SEARCHED
    return SEARCH_FAILED if m.discovery_status == "FAILED" else UNCHECKED


def department_state(d: "Data", m: Municipality, dtype: str) -> str:
    c = d.primary.get((m.id, dtype))
    if c is not None:
        return FOUND if c.verification_status in CONFIRMED else REVIEW
    state = search_state(m)
    return LACKS if state == SEARCHED else state


def deps(c: Contact) -> list[str]:
    return [l.department.department_type for l in c.department_links]


def load(s: Session) -> Data:
    munis = list(s.scalars(select(Municipality).where(Municipality.active)
                           .order_by(Municipality.region, Municipality.name_el)))
    contacts = list(s.scalars(select(Contact).where(Contact.active).options(
        selectinload(Contact.sources), selectinload(Contact.municipality), selectinload(Contact.department),
        selectinload(Contact.department_links).selectinload(ContactDepartment.department))))
    contacts.sort(key=lambda c: (c.municipality.region or "", c.municipality.name_el, -c.confidence_score, c.id))
    hosts: dict[int, set[str]] = defaultdict(set)
    for mid, v in s.execute(select(RegistrySource.municipality_id, RegistrySource.value)
                            .where(RegistrySource.field == "website")):
        if clean_url(v):
            hosts[mid].add(bare_host(v))
    primary: dict[tuple[int, str], tuple] = {}
    for c in contacts:
        if c.verification_status in UNUSABLE or c.contact_type == "SEPARATE_ENTITY" or c.do_not_contact:
            continue
        for l in c.department_links:
            rank = (c.manually_verified, bool(c.normalized_email), c.contact_type == "INSTITUTIONAL",
                    c.verification_status in CONFIRMED, STRENGTH.get(l.evidence_level, 0), c.confidence_score, -c.id)
            key = (c.municipality_id, l.department.department_type)
            if key not in primary or rank > primary[key][0]:
                primary[key] = (rank, c)
    return Data(munis, contacts, {k: v[1] for k, v in primary.items()}, hosts)


def statistics(s: Session, d: Data | None = None) -> dict:
    d = d or load(s)
    mail = {t: {m for (m, dt), c in d.primary.items() if dt == t and c.normalized_email} for t in DEP_EL}
    sure = {t: {m for (m, dt), c in d.primary.items()
                if dt == t and c.normalized_email and c.verification_status in CONFIRMED} for t in DEP_EL}
    checked = {m.id for m in d.munis if search_state(m) == SEARCHED}
    regions = defaultdict(lambda: [0, 0, 0, 0])
    four = set.intersection(*(mail[t] for t in PRIORITY_TYPES))
    any_ = set.union(*(mail[t] for t in PRIORITY_TYPES))
    for m in d.munis:
        r = regions[m.region or "-"]
        for i, ok in enumerate((True, m.id in checked, m.id in any_, m.id in four)):
            r[i] += ok
    return {
        "municipalities": len(d.munis), "with_website": sum(bool(m.website) for m in d.munis), "checked": len(checked),
        "emails_by_department": {t: len(mail[t]) for t in DEP_EL},
        "confirmed_by_department": {t: len(sure[t]) for t in DEP_EL},
        "all_four": len(four), "failed": sum(search_state(m) == SEARCH_FAILED for m in d.munis),
        "phones_by_department": {t: sum(1 for (m, dt), c in d.primary.items() if dt == t and c.normalized_phone)
                                 for t in DEP_EL},
        "unique_phones": len({c.normalized_phone for c in d.contacts if c.normalized_phone}),
        "with_afm": sum(bool(m.afm) for m in d.munis), "with_kimdis": sum(bool(m.kimdis_key) for m in d.munis),
        "with_diavgeia": sum(bool(m.diavgeia_uid) for m in d.munis),
        "unique_emails": len({c.normalized_email for c in d.contacts if c.normalized_email}),
        "contacts": len(d.contacts), "phone_only": sum(not c.normalized_email for c in d.contacts),
        "needs_review": sum(c.verification_status == "NEEDS_REVIEW" for c in d.contacts),
        "shared_phones": len(duplicates(s, Contact.normalized_phone)),
        "regions": {k: tuple(v) for k, v in sorted(regions.items())},
    }


# ---------------------------------------------------------------- workbook

HEAD = PatternFill("solid", fgColor="2E5090")
RED, YELLOW, GREEN, GREY = (PatternFill("solid", bgColor=x) for x in ("F8D7DA", "FFF3CD", "D4EDDA", "E9ECEF"))


def _width(header: str, values) -> float:
    """Fits the content, within limits: long texts wrap instead."""
    longest = max((min(len(str(v)), 60) for v in values if v is not None and not isinstance(v, datetime)), default=0)
    return min(max(max(map(len, header.split())) + 4, longest + 2, 10), 60)


def _sheet(wb: Workbook, title: str, headers: list[str], rows: list[list], links=()) -> None:
    """links: indexes of columns with URLs."""
    ws = wb.create_sheet(title)
    ws.append(headers)
    for row in rows:
        ws.append([safe(v) for v in row])
    for cell in ws[1]:
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), HEAD
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws.row_dimensions[1].height = 32
    for i, h in enumerate(headers):
        ws.column_dimensions[get_column_letter(i + 1)].width = _width(h, (r[i] for r in rows))
    for r in ws.iter_rows(min_row=2):
        for c in r:
            c.alignment = Alignment(vertical="top", wrap_text=len(str(c.value or "")) > 60)
            if isinstance(c.value, datetime):
                c.number_format = "dd/mm/yyyy"
        for i in links:
            c = r[i]
            if isinstance(c.value, str) and c.value.startswith(("http://", "https://")) and len(c.value) < 2000:
                c.hyperlink = c.value
                c.font = Font(color="0563C1", underline="single")
    ws.freeze_panes = "B2"
    last = get_column_letter(len(headers))
    ws.auto_filter.ref = f"A1:{last}{max(ws.max_row, 1)}"
    if not rows:
        return
    for i, h in enumerate(headers, 1):
        col = get_column_letter(i)
        rng = f"{col}2:{col}{ws.max_row}"
        if h.startswith("Βαθμός"):
            ws.conditional_formatting.add(rng, FormulaRule(formula=[f'AND(ISNUMBER({col}2),{col}2<50)'], fill=RED))
            ws.conditional_formatting.add(rng, CellIsRule(operator="greaterThanOrEqual", formula=["75"], fill=GREEN))
        elif h.startswith("Κατάσταση"):
            for text, fill in ((FOUND, GREEN), (SEARCHED, GREEN), (LACKS, RED), (SEARCH_FAILED, RED), (REVIEW, YELLOW),
                               (UNCHECKED, GREY), (STATUS_EL["NEEDS_REVIEW"], YELLOW), (STATUS_EL["INVALID"], RED),
                               (STATUS_EL["OFFICIAL_SOURCE_CONFIRMED"], GREEN), (STATUS_EL["MANUALLY_VERIFIED"], GREEN)):
                ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{text}"'], fill=fill))
        else:
            ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{MISSING}"'], fill=RED))
            ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{UNCHECKED}"'], fill=GREY))


CONTACT_HEAD = ["Δήμος", "Περιφέρεια", "Τμήμα", "Όλα τα τμήματα", "Email", "Τηλέφωνο", "Όνομα (δημοσιευμένο)", "Ιδιότητα", "Είδος",
                "Κατάσταση", "Βαθμός βεβαιότητας", "Ανάλυση βαθμού", "Λόγος ελέγχου", "Τεκμήριο", "Πηγή",
                "Πλήθος πηγών", "Ημερομηνία εύρεσης", "Τελευταία επιβεβαίωση", "Να μη γίνει επαφή", "Α/Α"]
CONTACT_LINK = (CONTACT_HEAD.index("Πηγή"),)


def export(cfg, s: Session, out: Path | None = None) -> Path:
    d = load(s)
    st = statistics(s, d)
    mx = MxChecker(cfg, network=False)
    wb = Workbook()
    _dashboard(wb.active, st)

    def contact_row(c: Contact, dep: str | None = None) -> list:
        hosts = d.hosts[c.municipality_id]
        known_mx = mx(c.normalized_email.rsplit("@", 1)[1]) if c.normalized_email else None
        parts = {} if c.manually_verified else score(c, hosts, known_mx)
        link = next((l for l in c.department_links if l.department.department_type == dep), None) or next(
            (l for l in c.department_links if l.department is c.department), None)
        src = sorted(c.sources, key=lambda x: (x.source_type == "REGISTRY", x.id))
        reasons = review_reasons(c, hosts) if c.verification_status == "NEEDS_REVIEW" else []
        shown = dep or (c.department.department_type if c.department else "UNKNOWN")
        return [c.municipality.name_el, c.municipality.region, DEP_EL[shown], ", ".join(DEP_EL[x] for x in deps(c)),
                c.email or MISSING, phone_text(c.normalized_phone) or MISSING, c.contact_name or "",
                c.job_title or "",
                TYPE_EL.get(c.contact_type, c.contact_type), STATUS_EL[c.verification_status], c.confidence_score,
                " + ".join(f"{k} {v}" for k, v in parts.items() if v), ", ".join(reasons),
                link.evidence_text if link else "", src[0].source_url if src else "", len(src), c.first_seen_at,
                c.last_seen_at,
                "ΝΑΙ" if c.do_not_contact else "", c.id]

    def by_dep(*types) -> list[list]:
        return [contact_row(c, t) for t in types for c in d.contacts if t in deps(c)]

    heads = ["Δήμος", "Περιφέρεια", "Περιφερειακή Ενότητα", "Κατάσταση αναζήτησης", "Τελευταίος έλεγχος",
             "Κωδικός ΕΛΣΤΑΤ", "ΑΦΜ", "UID Διαύγειας", "Κωδικός ΚΗΜΔΗΣ", "Ιστοσελίδα", "Διεύθυνση", "ΤΚ",
             "Γενικό τηλέφωνο", "Γενικό email"]
    for t in TARGETS:
        heads += [f"Κατάσταση: {DEP_EL[t]}", f"{DEP_EL[t]}: email", f"{DEP_EL[t]}: τηλέφωνο", f"Βαθμός: {DEP_EL[t]}"]
    rows, missing = [], []
    for m in d.munis:
        state = search_state(m)
        registry = [m.official_code, m.afm, m.diavgeia_uid, m.kimdis_key, m.website, m.postal_address, m.postal_code,
                    phone_text(m.general_phone), m.general_email]
        row = [m.name_el, m.region, m.regional_unit, state, m.last_checked_at] + [v or MISSING for v in registry]
        states = {t: department_state(d, m, t) for t in TARGETS}
        for t in TARGETS:
            c = d.primary.get((m.id, t))
            blank = MISSING if state == SEARCHED else ""
            row += [states[t], c.email or blank, phone_text(c.normalized_phone) or blank, c.confidence_score] if c \
                else [states[t], blank, blank, None]
        rows.append(row)
        gaps = [f for f, v in zip(heads[5:14], registry) if not v]
        if state != UNCHECKED and any(x != FOUND for x in states.values()) or gaps:
            missing.append([m.name_el, m.region, state, sum(x == LACKS for x in states.values())] +
                           [states[t] for t in TARGETS] +
                           [", ".join(gaps), m.general_email or MISSING, phone_text(m.general_phone) or MISSING,
                            m.website or MISSING])
    _sheet(wb, "Municipalities", heads, rows, links=(heads.index("Ιστοσελίδα"),))
    for title, data in (("All Contacts", [contact_row(c) for c in d.contacts]), ("Protocol", by_dep("PROTOCOL")),
                        ("Procurement", by_dep("PROCUREMENT", "FINANCIAL_SERVICES")),
                        ("Sports", by_dep("SPORTS", "CULTURE_AND_SPORTS", "SPORTS_FACILITIES")),
                        ("Technical Services", by_dep("TECHNICAL_SERVICES")),
                        ("Deputy Mayors", by_dep("DEPUTY_MAYOR_SPORTS"))):
        _sheet(wb, title, CONTACT_HEAD, data, CONTACT_LINK)
    head = ["Δήμος", "Περιφέρεια", "Κατάσταση αναζήτησης", "Πλήθος τμημάτων χωρίς επαφή"] + \
        [f"Κατάσταση: {DEP_EL[t]}" for t in TARGETS] + ["Ελλείψεις μητρώου", "Γενικό email", "Γενικό τηλέφωνο", "Ιστοσελίδα"]
    _sheet(wb, "Missing Information", head, missing, links=(len(head) - 1,))
    _procurement(wb, s)
    _sheet(wb, "Needs Review", CONTACT_HEAD,
           [contact_row(c) for c in d.contacts if c.verification_status == "NEEDS_REVIEW"], CONTACT_LINK)
    sources = [[m.name_el, "Μητρώο", FIELD_EL.get(r.field, r.field), r.value, r.source, r.source_url, r.retrieved_at]
               for m in d.munis for r in sorted(m.registry_sources, key=lambda r: (r.field, r.source))]
    sources += [[c.municipality.name_el, "Επαφή", DEP_EL[c.department.department_type if c.department else "UNKNOWN"],
                 c.email or phone_text(c.normalized_phone), x.source_type, x.source_url, x.extracted_at]
                for c in d.contacts for x in c.sources]
    _sheet(wb, "Sources", ["Δήμος", "Αφορά", "Στοιχείο / τμήμα", "Τιμή", "Πηγή", "Σύνδεσμος", "Ημερομηνία"], sources,
           links=(5,))
    errors, latest = [], set()
    names = {m.id: m.name_el for m in d.munis}
    for r in s.scalars(select(DiscoveryRun).order_by(DiscoveryRun.id.desc())):
        if r.municipality_id in latest:  # only the last run of each municipality
            continue
        latest.add(r.municipality_id)
        for e in json.loads(r.error_details or "[]"):
            info = e["error"].startswith("INFO: ")
            errors.append([names.get(r.municipality_id, ""), r.started_at, "Σημείωση" if info else "Πρόβλημα", e["url"],
                           e["error"].removeprefix("INFO: ")])
    _sheet(wb, "Errors", ["Δήμος", "Ημερομηνία", "Είδος", "Σελίδα", "Περιγραφή"], errors, links=(3,))
    out = out or cfg.export_dir / FILENAME
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


def _dashboard(ws, st: dict) -> None:
    ws.title = "Dashboard"
    total, e, ok = st["municipalities"], st["emails_by_department"], st["confirmed_by_department"]
    ws.append(["Βάση Δήμων – Επισκόπηση"])
    ws.append([f"Ενημέρωση: {datetime.now():%d/%m/%Y %H:%M}. Επαφές έχουν αναζητηθεί σε {st['checked']} από {total} δήμους."])
    ws.append([])
    ws.append(["Μέτρηση", "Σύνολο", "Από επίσημη πηγή, χωρίς εκκρεμότητα"])
    head = [4]
    for label, a, b in [
            ("Καταχωρημένοι δήμοι", total, None), ("Δήμοι με επίσημη ιστοσελίδα", st["with_website"], None),
            ("Δήμοι που ελέγχθηκαν για επαφές", st["checked"], None),
            ("Δήμοι όπου η αναζήτηση απέτυχε", st["failed"], None),
            ("Δήμοι με ΑΦΜ", st["with_afm"], None), ("Δήμοι με UID Διαύγειας", st["with_diavgeia"], None),
            ("Δήμοι με κωδικό ΚΗΜΔΗΣ", st["with_kimdis"], None),
            *((f"Δήμοι με email: {DEP_EL[t]}", e[t], ok[t]) for t in TARGETS),
            ("Δήμοι και με τα τέσσερα βασικά τμήματα", st["all_four"], None),
            ("Μοναδικές διευθύνσεις email", st["unique_emails"], None),
            ("Μοναδικά τηλέφωνα", st["unique_phones"], None),
            ("Επαφές που θέλουν χειροκίνητο έλεγχο", st["needs_review"], None)]:
        ws.append([label, a, b])
    ws.append([])
    ws.append(["Κάλυψη ανά περιφέρεια", "Δήμοι", "Ελέγχθηκαν", "Με email σε ≥1 βασικό τμήμα", "Και στα 4 τμήματα",
               "Κάλυψη % (≥1 τμήμα / όλοι οι δήμοι)"])
    head.append(ws.max_row)
    for name, (n, c, some, four) in st["regions"].items():
        ws.append([name, n, c, some, four, some / n if n else 0])
        ws.cell(ws.max_row, 6).number_format = "0.0%"
    ws.append([])
    ws.append(["Μια δημοσιευμένη διεύθυνση δεν σημαίνει άδεια για εμπορική επικοινωνία. Έγκυρο domain δεν "
               "αποδεικνύει ότι υπάρχει το γραμματοκιβώτιο."])
    ws["A1"].font = Font(bold=True, size=16)
    for r in head:
        for c in ws[r]:
            c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), HEAD, Alignment(wrap_text=True)
    for col, w in zip("ABCDEF", (46, 12, 22, 20, 16, 22)):
        ws.column_dimensions[col].width = w


def _procurement(wb: Workbook, s: Session) -> None:
    q = select(ProcurementLink, Municipality).join(Municipality).where(ProcurementLink.review_status != "REJECTED")
    found = s.execute(q).all()
    order = {x: i for i, x in enumerate(PROCUREMENT_STAGES)}
    last = {}  # the most advanced record of each purchase is the one to count
    for l, m in found:
        g = l.procurement_group or l.external_record_key
        if g not in last or (order[l.stage], l.event_date or "") > (order[last[g].stage], last[g].event_date or ""):
            last[g] = l
    number = {g: i for i, g in enumerate(sorted(last, key=lambda g: (last[g].event_date or ""), reverse=True), 1)}
    rows = []
    for l, m in sorted(found, key=lambda x: (number[x[0].procurement_group or x[0].external_record_key],
                                             order[x[0].stage], x[0].event_date or "")):
        g = l.procurement_group or l.external_record_key
        rows.append([m.name_el, m.region, number[g], STAGE_EL[l.stage], "ΝΑΙ" if last[g] is l else "", l.source,
                     l.external_reference, l.event_date or "", l.title or "", l.amount, l.supplier or "", l.url or "",
                     METHOD_EL.get(l.match_method, l.match_method), l.confidence_score,
                     REVIEW if l.review_status == "NEEDS_REVIEW" else "Επιβεβαιωμένη"])
    _sheet(wb, "Procurement History",
           ["Δήμος (αγοραστής)", "Περιφέρεια", "Αρ. προμήθειας", "Στάδιο", "Μετράει στα σύνολα", "Πηγή", "Κωδικός",
            "Ημερομηνία", "Τίτλος", "Ποσό (€)", "Ανάδοχος (προμηθευτής)", "Σύνδεσμος", "Τρόπος αντιστοίχισης",
            "Βαθμός αντιστοίχισης", "Κατάσταση αντιστοίχισης"], rows, links=(11,))
