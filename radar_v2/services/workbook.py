"""Excel exports for LEDit Radar 2.0 (private; written to %APPDATA%\\LEDitRadar\\radar_v2\\exports, never the repo)."""
from __future__ import annotations

import os
from datetime import datetime
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import intel

HEAD = PatternFill("solid", fgColor="1F2A44")
REVIEW = {"UNREVIEWED": "Μη ελεγμένη", "CONFIRMED": "Επιβεβαιωμένη", "CORRECTED": "Διορθωμένη", "REJECTED": "Απορρίφθηκε",
          "OUTDATED": "Παλιά"}


def export_dir() -> Path:
    d = Path(os.environ.get("LEDIT_RADAR_V2_DATA") or Path(os.environ.get("APPDATA", Path.home())) / "LEDitRadar" / "radar_v2") / "exports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _sheet(wb: Workbook, title: str, header: list[str], rows: list[list], widths: list[int] | None = None):
    ws = wb.create_sheet(title[:31])
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEAD
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for r in rows:
        ws.append(["" if v is None else v for v in r])
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    for i, w in enumerate(widths or [18] * len(header), 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    return ws


def _source(c: dict) -> str:
    return " | ".join(sorted({s["source_url"] for s in c.get("sources", []) if s.get("source_url")}))


def _dept(c: dict) -> str:
    return intel.ROLE[c["intel"]["role"]]["label"]


def pilot_rows(model: dict) -> list[list]:
    rows = []
    for m in model["municipalities"]:
        if not m["searched"]:
            continue
        rec = m["recommendations"]
        def mark(role):
            k = rec[role]["primary"]
            if not k:
                return "—"
            c = next(c for c in model["contacts"] if c["key"] == k and c["municipality_id"] == m["id"])
            return c.get("email") or c.get("phone")
        rows.append([m["name_el"], m["contact_count"], m["unique_emails"], m["recommended_count"],
                     *[mark(r) for r in intel.PRIMARY],
                     ", ".join(intel.ROLE[r]["label"] for r in m["missing_roles"]) or "—", m["recommended_confidence"]])
    return rows


PILOT_HEADER = ["Δήμος", "Επαφές", "Μοναδικά email", "Προτεινόμενες", "Πρωτόκολλο", "Προμήθειες", "Αθλητισμός",
                "Αντιδήμαρχος Αθλητισμού", "Τεχνικές Υπηρεσίες", "Αθλητικές Εγκαταστάσεις", "Λείπουν", "Βαθμός εμπιστοσύνης"]
# intel.PRIMARY order: PROTOCOL, PROCUREMENT, SPORTS, DEPUTY_MAYOR_SPORTS, TECHNICAL_SERVICES, SPORTS_FACILITIES


def contact_row(c: dict, m: dict) -> list:
    i = c["intel"]
    return [m["name_el"], m["region"], _dept(c), intel.TIER_LABEL[i["tier"]], c.get("department_name_el"), c.get("contact_name"),
            c.get("job_title"), c.get("email"), c.get("phone"), i["confidence"], i["relevance"],
            c.get("verification_status"), REVIEW.get(c["review_state"], c["review_state"]),
            "Ναι" if c["preferred_for"] else "", "Ναι" if c["approved_outreach"] else "", "Ναι" if c["dnc"] else "",
            _source(c), (c.get("last_seen_at") or "")[:10]]


CONTACT_HEADER = ["Δήμος", "Περιφέρεια", "Τμήμα LEDit", "Βαθμίδα", "Τμήμα (πηγή)", "Όνομα", "Θέση", "Email", "Τηλέφωνο",
                  "Εμπιστοσύνη δεδομένων", "Εμπορική συνάφεια", "Κατάσταση μηχανής", "Έλεγχος", "Προτιμώμενη",
                  "Εγκρίθηκε για επικοινωνία", "Να μη γίνει επικοινωνία", "Πηγή", "Τελευταία εμφάνιση"]


def recommended_rows(model: dict, codes: set[str] | None = None) -> list[list]:
    """Relevant candidates only: one row per unique email (or phone) per municipality, with every role it serves."""
    by_id = {m["id"]: m for m in model["municipalities"]}
    groups: dict[tuple, dict] = {}
    for c in model["contacts"]:
        m = by_id[c["municipality_id"]]
        if codes and m["official_code"] not in codes:
            continue
        if not c["eligible"] or c["intel"]["tier"] not in (1, 2) or c["intel"]["relevance"] < 50:
            continue
        ident = (m["id"], c.get("normalized_email") or "p:" + (c.get("normalized_phone") or ""))
        g = groups.setdefault(ident, {"c": c, "m": m, "roles": set(), "primary": set()})
        g["roles"].add(c["intel"]["role"])
        g["primary"] |= set(c["recommended_for"])
        if c["intel"]["relevance"] > g["c"]["intel"]["relevance"]:
            g["c"] = c
    rows = []
    for g in sorted(groups.values(), key=lambda g: (g["m"]["name_el"], g["c"]["intel"]["tier"], -g["c"]["intel"]["relevance"])):
        c, m, i = g["c"], g["m"], g["c"]["intel"]
        rows.append([m["name_el"], m["region"], ", ".join(intel.ROLE[r]["label"] for r in sorted(g["roles"], key=lambda r: [k for k, *_ in intel.ROLES].index(r))),
                     ", ".join(intel.ROLE[r]["label"] for r in g["primary"]) or "εναλλακτική",
                     c.get("email"), c.get("phone"), c.get("contact_name"), c.get("job_title"), i["confidence"], i["relevance"],
                     "θεσμικό" if i["institutional"] else ("προσωπικό" if i["personal"] else i["domain"].lower()),
                     REVIEW.get(c["review_state"], c["review_state"]), "Ναι" if c["approved_outreach"] else "Όχι", _source(c)])
    return rows


REC_HEADER = ["Δήμος", "Περιφέρεια", "Τμήματα", "Κύρια επαφή για", "Email", "Τηλέφωνο", "Όνομα", "Θέση",
              "Εμπιστοσύνη δεδομένων", "Εμπορική συνάφεια", "Τύπος διεύθυνσης", "Έλεγχος", "Εγκρίθηκε για επικοινωνία", "Πηγή"]


def build_workbook(model: dict, codes: set[str] | None = None) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    munis = [m for m in model["municipalities"] if not codes or m["official_code"] in codes]
    by_id = {m["id"]: m for m in munis}
    _sheet(wb, "Δήμοι", ["Κωδικός", "Δήμος", "Περιφέρεια", "Περιφερειακή ενότητα", "ΑΦΜ", "Ιστότοπος", "Γενικό email",
                          "Γενικό τηλέφωνο", "Αναζήτηση", "Επαφές", "Μοναδικά email", "Προτεινόμενες", "Εμπορική κατάσταση"],
           [[m["official_code"], m["name_el"], m["region"], m["regional_unit"], m["afm"], m["website"], m["general_email"],
             m["general_phone"], m["discovery_status"], m["contact_count"], m["unique_emails"], m["recommended_count"],
             m["commercial_status"]] for m in munis], [9, 30, 24, 24, 12, 30, 28, 16, 14, 9, 9, 9, 16])
    _sheet(wb, "Επαφές", CONTACT_HEADER,
           [contact_row(c, by_id[c["municipality_id"]]) for c in model["contacts"] if c["municipality_id"] in by_id],
           [26, 20, 24, 16, 30, 22, 22, 30, 16, 10, 10, 18, 14, 10, 10, 10, 50, 12])
    _sheet(wb, "Ποιότητα πιλοτικού", PILOT_HEADER,
           [r for r in pilot_rows(model) if not codes or r[0] in {m["name_el"] for m in munis}],
           [26, 9, 10, 10, 28, 28, 28, 28, 28, 28, 40, 10])
    _sheet(wb, "LEDIT Recommended Contacts", REC_HEADER, recommended_rows(model, codes),
           [26, 20, 34, 30, 30, 16, 22, 22, 10, 10, 12, 14, 12, 50])
    info = wb.create_sheet("Πληροφορίες")
    for row in [["Δημιουργήθηκε", datetime.now().isoformat(timespec="seconds")],
                ["Βάση δήμων", model["database_file"]], ["Τελευταία αλλαγή βάσης", model["database_modified"]],
                ["Εμπιστοσύνη δεδομένων", "Πόσο σίγουρο είναι ότι η διεύθυνση/τηλέφωνο είναι πραγματικό, τρέχον και του δήμου (0-100)."],
                ["Εμπορική συνάφεια", "Πόσο χρήσιμη είναι η επαφή για πώληση οθονών LED και χρονομέτρησης (0-100). Ξεχωριστό από την εμπιστοσύνη."],
                ["Προσοχή", "Ιδιωτικά δεδομένα επαφών. Μην δημοσιεύετε το αρχείο. Καμία επαφή δεν εγκρίνεται αυτόματα για επικοινωνία."]]:
        info.append(row)
    info.column_dimensions["A"].width = 26
    info.column_dimensions["B"].width = 110
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def save(model: dict, codes: set[str] | None = None, name: str | None = None) -> Path:
    data = build_workbook(model, codes)
    p = export_dir() / (name or f"LEDit_Radar_contacts_{datetime.now():%Y%m%d_%H%M%S}.xlsx")
    p.write_bytes(data)
    return p
