"""Contact intelligence for LEDit Radar 2.0 (pure Python, standard library only).

Two scores, never mixed:
  * data confidence (0-100)      - how sure we are the address/phone is real, current and the municipality's
  * commercial relevance (0-100) - how useful the contact is for selling LED displays and timing systems

Inputs: the municipalities database (read-only) and the radar_v2 overlay (user decisions, see overlay.py).
The overlay always wins over the base data, and nothing here writes to either database.
"""
from __future__ import annotations

import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

# ------------------------------------------------------------------ text helpers

_LOOK = str.maketrans("ABEHIKMNOPTXYZ", "ΑΒΕΗΙΚΜΝΟΡΤΧΥΖ")


def norm(s: str | None) -> str:
    """Upper case, no accents, Latin look-alikes folded to Greek inside Greek words."""
    if not s:
        return ""
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").upper()
    return re.sub(r"\s+", " ", " ".join(w.translate(_LOOK) if re.search(r"[Α-Ω]", w) else w for w in s.split()))


def host_of(url_or_mail: str | None) -> str:
    s = (url_or_mail or "").strip().lower()
    s = s.rsplit("@", 1)[-1] if "@" in s and "://" not in s else re.sub(r"^[a-z]+://", "", s).split("/")[0]
    return s.removeprefix("www.").split(":")[0]


FREEMAIL = {"gmail.com", "yahoo.gr", "yahoo.com", "hotmail.com", "hotmail.gr", "outlook.com", "otenet.gr",
            "windowslive.com", "live.com", "icloud.com", "in.gr", "freemail.gr", "hol.gr", "forthnet.gr"}
SHARED_PUBLIC = {"kep.gov.gr": "ΚΕΠ (κοινή κρατική διεύθυνση)"}

# ------------------------------------------------------------------ commercial roles

# Order = display order. tier: 1 primary, 2 secondary.
ROLES: list[tuple[str, str, int, int]] = [
    # key, label, tier, base relevance
    ("PROTOCOL", "Κεντρικό Πρωτόκολλο", 1, 92),
    ("PROCUREMENT", "Τμήμα Προμηθειών", 1, 100),
    ("SPORTS", "Διεύθυνση / Τμήμα Αθλητισμού", 1, 95),
    ("DEPUTY_MAYOR_SPORTS", "Αντιδήμαρχος Αθλητισμού", 1, 90),
    ("TECHNICAL_SERVICES", "Τεχνικές Υπηρεσίες", 1, 85),
    ("SPORTS_FACILITIES", "Αθλητικές Εγκαταστάσεις", 1, 88),
    ("MAYOR", "Δήμαρχος / Γραφείο Δημάρχου", 2, 60),
    ("FINANCE", "Οικονομικές Υπηρεσίες", 2, 55),
    ("EDUCATION", "Διεύθυνση Παιδείας", 2, 45),
    ("CULTURE", "Διεύθυνση Πολιτισμού", 2, 50),
    ("DEPUTY_MAYOR_TECHNICAL", "Αντιδήμαρχος Τεχνικών Έργων", 2, 58),
    ("MUNICIPAL_WORKS", "Δημοτικά Έργα", 2, 52),
    ("ADMINISTRATION", "Διοίκηση", 2, 40),
    ("OTHER", "Λοιπά τμήματα", 3, 12),
]
ROLE = {k: {"key": k, "label": l, "tier": t, "base": b} for k, l, t, b in ROLES}
PRIMARY = [k for k, _, t, _ in ROLES if t == 1]
SECONDARY = [k for k, _, t, _ in ROLES if t == 2]
TIER_LABEL = {1: "Κύριος στόχος", 2: "Δευτερεύων στόχος", 3: "Λοιπές επαφές"}

# Module department type -> commercial role (before text refinements).
FROM_TYPE = {
    "PROTOCOL": "PROTOCOL", "PROCUREMENT": "PROCUREMENT", "SPORTS": "SPORTS", "CULTURE_AND_SPORTS": "SPORTS",
    "DEPUTY_MAYOR_SPORTS": "DEPUTY_MAYOR_SPORTS", "TECHNICAL_SERVICES": "TECHNICAL_SERVICES",
    "SPORTS_FACILITIES": "SPORTS_FACILITIES", "MAYOR_OFFICE": "MAYOR", "FINANCIAL_SERVICES": "FINANCE",
    "EDUCATION": "EDUCATION", "ADMINISTRATION": "ADMINISTRATION", "GENERAL": "OTHER", "OTHER": "OTHER",
    "UNKNOWN": "OTHER",
}
# Text refinements on the evidence (normalised). First match wins; applied only where it makes the role more precise.
REFINE = [(k, re.compile(p)) for k, p in [
    ("DEPUTY_MAYOR_SPORTS", r"ΑΝΤΙΔΗΜΑΡΧ\w*.{0,60}ΑΘΛΗΤ"),
    ("DEPUTY_MAYOR_TECHNICAL", r"ΑΝΤΙΔΗΜΑΡΧ\w*.{0,60}(?:ΤΕΧΝΙΚ|ΕΡΓΩΝ|ΗΛΕΚΤΡΟΜΗΧ)"),
    ("MUNICIPAL_WORKS", r"ΔΗΜΟΤΙΚ\w* ΕΡΓ"),
    ("CULTURE", r"ΠΟΛΙΤΙΣΜ(?!.{0,40}ΑΘΛΗΤ)"),
]]
# Email local-part hints, only used to detect classification disagreements in the audit.
LOCAL_HINT = [(k, re.compile(p)) for k, p in [
    ("PROCUREMENT", r"prom[ih]?ith|promhth|prom$|promam|diagonism|procure|supplies"),
    ("PROTOCOL", r"proto[ck]ol|kentrik\w*gram|protokolo"),
    ("SPORTS", r"ath?lit|athlht|sport"),
    ("TECHNICAL_SERVICES", r"te[xc]h?ni[kc]|texn|^ty(?:pd|dk)?$|^dty|erga$|technical"),
    ("MAYOR", r"^(?:dimar[xc]h?|dhmar[xc]h?|mayor|gr\w*dimar)"),
    ("EDUCATION", r"paideia|sxol|schol"),
    ("FINANCE", r"oikonom|logist|tameio|esod"),
]]
# Words that show a contact really belongs to the role (searched in the contact's own evidence).
ROLE_WORDS = {k: re.compile(p) for k, p in {
    "PROTOCOL": r"ΠΡΩΤΟΚΟΛΛ|ΓΡΑΜΜΑΤΕΙΑ|PROTO[CK]OL",
    "PROCUREMENT": r"ΠΡΟΜΗΘΕΙ|ΠΡΟΜΗΘΕΥΤΙΚ|ΔΙΑΓΩΝΙΣΜ|ΑΝΑΘΕΣ|ΠΡΟΜΗΘ|PROM",
    "SPORTS": r"ΑΘΛΗΤ|ΑΘΛΗΣ|ΑΘΛΗΜΑΤ|SPORT|ATHL",
    "DEPUTY_MAYOR_SPORTS": r"ΑΘΛΗΤ|ΑΘΛΗΣ",
    "TECHNICAL_SERVICES": r"ΤΕΧΝΙΚ|ΗΛΕΚΤΡΟΜΗΧΑΝΟΛΟΓ|ΕΡΓΩΝ|ΜΕΛΕΤΩΝ|ΥΠΟΔΟΜ|TEXN|TECHN",
    "SPORTS_FACILITIES": r"ΓΥΜΝΑΣΤΗΡ|ΚΟΛΥΜΒΗΤΗΡ|ΓΗΠΕΔ|ΣΤΑΔΙ|ΑΘΛΗΤΙΚ\w* (?:ΚΕΝΤΡ|ΕΓΚΑΤΑΣΤ|ΧΩΡ)|ΑΘΛΗΤΙΚΟ ΚΕΝΤΡΟ|ΠΙΣΙΝ",
    "MAYOR": r"ΔΗΜΑΡΧ|MAYOR|DIMAR",
    "FINANCE": r"ΟΙΚΟΝΟΜΙΚ|ΛΟΓΙΣΤ|ΤΑΜΕΙ|ΕΣΟΔ|ΔΑΠΑΝ|OIKONOM",
    "EDUCATION": r"ΠΑΙΔΕΙ|ΣΧΟΛ|ΕΚΠΑΙΔ|PAIDEI|SXOL",
    "CULTURE": r"ΠΟΛΙΤΙΣΜ|POLITISM|CULTUR",
    "DEPUTY_MAYOR_TECHNICAL": r"ΤΕΧΝΙΚ|ΕΡΓΩΝ|ΥΠΟΔΟΜ",
    "MUNICIPAL_WORKS": r"ΕΡΓ",
    "ADMINISTRATION": r"ΔΙΟΙΚΗΤ|ΔΙΟΙΚΗΣ|ΓΡΑΜΜΑΤ|ΠΡΟΣΩΠΙΚ|ΑΝΘΡΩΠΙΝ",
}.items()}
DEPUTY = re.compile(r"ΑΝΤΙΔΗΜΑΡΧ\w*\s+((?:\S+\s*){1,6})")
# Clubs, associations and other organisations that publish on the municipality's site but are not the municipality.
THIRD_PARTY = re.compile(r"ΣΥΛΛΟΓΟΣ|ΣΩΜΑΤΕΙΟ|\bΑ\.?Σ\.?\b|ΑΘΛΗΤΙΚΟΣ ΟΜΙΛΟΣ|\bΓ\.?Σ\.?\b|\bΑ\.?Ο\.?\b|ΑΚΑΔΗΜΙΑ ΠΟΔΟΣΦ|ΦΙΛΑΘΛ")
SUPPLIER_WORDS = re.compile(r"\bΠΡΟΣ\b|ΟΙΚΟΝΟΜΙΚ\w* ΦΟΡΕΑ|\bΑΝΑΔΟΧ|\bΠΡΟΜΗΘΕΥΤ|\bΣΥΜΒΑΛΛΟΜΕΝ")
# Mailbox names that point at a different portfolio than sports / technical work (e.g. antenvironment@ = deputy mayor
# for the environment, poleodomia@ = town-planning desk).
OTHER_PORTFOLIO = re.compile(r"environ|perivall|prasin|kathar|anakykl|recycl|politism|cultur|paidei|koinonik|social|"
                             r"touris|tourism|poleodom|polodom|civil|politikh?prostas|pprostas")
PERSONAL_LOCAL = re.compile(r"^[a-z]{2,}[._-][a-z]{2,}$|^[a-z]\.?[a-z]{3,}\d*$")

ACTIVE_STATES = {"CONFIRMED", "CORRECTED"}
BLOCKED_STATES = {"REJECTED", "OUTDATED"}


# ------------------------------------------------------------------ loading (read-only)

def connect_ro(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def load_base(path: Path) -> dict:
    """Everything the intelligence layer needs from the municipalities database, read-only."""
    db = connect_ro(path)
    q = lambda sql, *a: [dict(r) for r in db.execute(sql, a)]
    munis = q("select * from municipalities order by name_el")
    contacts = q("""select c.*, d.department_type, d.department_name_el from contacts c
                    left join departments d on d.id = c.department_id""")
    links = q("""select cd.contact_id, cd.evidence_level, cd.evidence_text, d.department_type
                 from contact_departments cd join departments d on d.id = cd.department_id""")
    sources = q("""select contact_id, source_url, source_type, source_title, evidence_text, extracted_at,
                          source_publication_date from contact_sources""")
    runs = q("""select r.*, m.name_el from discovery_runs r join municipalities m on m.id = r.municipality_id
                order by r.started_at""")
    procurement = q("select * from municipality_procurement_links")
    registry = q("select municipality_id, field, source, source_url, retrieved_at from registry_sources")
    suppressed = {r["normalized_email"] for r in q("select normalized_email from suppressions")}
    db.close()
    by_c = defaultdict(list)
    for l in links:
        by_c[l["contact_id"]].append(l)
    by_s = defaultdict(list)
    for s in sources:
        by_s[s["contact_id"]].append(s)
    for c in contacts:
        c["links"] = by_c.get(c["id"], [])
        c["sources"] = by_s.get(c["id"], [])
    return {"municipalities": munis, "contacts": contacts, "discovery_runs": runs, "procurement_links": procurement,
            "registry_sources": registry, "suppressed": suppressed,
            "database_file": str(path), "database_modified": datetime.fromtimestamp(path.stat().st_mtime).isoformat()}


def contact_key(c: dict) -> str:
    """Stable across database rebuilds: e:<normalized email>, else p:<normalized phone>."""
    if c.get("normalized_email"):
        return "e:" + c["normalized_email"]
    if c.get("normalized_phone"):
        return "p:" + c["normalized_phone"]
    return f"id:{c['id']}"


def norm_email(e: str | None) -> str | None:
    e = (e or "").strip().lower()
    return e or None


def norm_phone(p: str | None) -> str | None:
    """Same form as the municipalities module: +30XXXXXXXXXX for Greek numbers."""
    d = re.sub(r"\D", "", p or "")
    if d.startswith("0030"):
        d = d[2:]
    if len(d) == 10 and d[0] in "26":
        d = "30" + d
    if not d:
        return None
    return "+" + d if d.startswith("30") and len(d) == 12 else d


# ------------------------------------------------------------------ classification

def official_hosts(m: dict, all_munis: list[dict]) -> set[str]:
    hosts = {host_of(m.get("website"))} - {""}
    mail = host_of(m.get("general_email")) if m.get("general_email") else ""
    if mail and mail not in FREEMAIL and sum(host_of(x.get("general_email")) == mail for x in all_munis) == 1:
        hosts.add(mail)
    return hosts


def domain_relation(email: str | None, hosts: set[str]) -> str:
    """OFFICIAL / SHARED_PUBLIC / FREEMAIL / OTHER / NONE"""
    if not email:
        return "NONE"
    h = host_of(email)
    if any(h == x or h.endswith("." + x) for x in hosts):
        return "OFFICIAL"
    if h in SHARED_PUBLIC or h.endswith(".gov.gr"):
        return "SHARED_PUBLIC"
    if h in FREEMAIL:
        return "FREEMAIL"
    return "OTHER"


def evidence_text(c: dict) -> str:
    parts = [c.get("job_title"), c.get("contact_name")] + [l.get("evidence_text") for l in c.get("links", [])]
    return " | ".join(p for p in parts if p)


def role_of(dep_type: str | None, text: str) -> str:
    base = FROM_TYPE.get(dep_type or "UNKNOWN", "OTHER")
    n = norm(text)
    for k, rx in REFINE:
        if rx.search(n):
            # a deputy mayor for sports/technical is more precise than SPORTS / TECHNICAL_SERVICES / OTHER
            if k == "DEPUTY_MAYOR_SPORTS" or (k == "DEPUTY_MAYOR_TECHNICAL" and base in ("TECHNICAL_SERVICES", "OTHER", "MAYOR")):
                return k
            if k in ("MUNICIPAL_WORKS", "CULTURE") and base == "OTHER":
                return k
    return base


def local_hint(email: str | None) -> str | None:
    local = (email or "").split("@")[0].lower()
    return next((k for k, rx in LOCAL_HINT if rx.search(local)), None) if local else None


@dataclass
class Intel:
    key: str
    roles: list[str]
    role: str
    tier: int
    relevance: int
    relevance_reasons: list[str] = field(default_factory=list)
    confidence: int = 0
    confidence_reasons: list[str] = field(default_factory=list)
    domain: str = "NONE"
    personal: bool = False
    supplier_suspect: bool = False
    supplier_reasons: list[str] = field(default_factory=list)
    shared_phone_with: int = 0
    hint_disagrees: bool = False
    explicit: bool = False
    third_party: bool = False
    role_mismatch: str | None = None
    institutional: bool = False
    evidence_level: str | None = None
    latest_source: str | None = None


LEVEL_RANK = {"line": 0, "near": 1, "heading": 2, "registry": 2, "email": 3, "page": 4, None: 5}
LEVEL_POINTS = {"line": 10, "near": 7, "heading": 4, "registry": 6, "email": 2, "page": 0}


def _date(s) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00")[:26])
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def analyse(c: dict, m: dict, hosts: set[str], override: dict | None, phone_counts: Counter, now: datetime) -> Intel:
    o = override or {}
    fields = o.get("fields") or {}
    email = fields.get("email", c.get("email"))
    text = evidence_text(c) + " | " + " ".join(str(fields.get(k) or "") for k in ("contact_name", "job_title"))
    dep_types = [c.get("department_type")] + [l["department_type"] for l in c.get("links", [])]
    roles = list(dict.fromkeys(role_of(t, text) for t in dep_types if t))
    if o.get("role"):
        roles = [o["role"]] + [r for r in roles if r != o["role"]]
    roles = roles or ["OTHER"]
    roles.sort(key=lambda r: (ROLE[r]["tier"], [k for k, *_ in ROLES].index(r)))
    if o.get("role"):
        roles.remove(o["role"]); roles.insert(0, o["role"])
    role = roles[0]
    rel_domain = domain_relation(email, hosts)
    local = (email or "").split("@")[0].lower()
    personal = c.get("contact_type") == "INDIVIDUAL" or (bool(local) and bool(PERSONAL_LOCAL.match(local)) and rel_domain == "OFFICIAL"
                                                        and local_hint(email) is None and not re.search(r"\d{2,}", local)
                                                        and len(local) > 6 and "." in local)
    levels = [l.get("evidence_level") for l in c.get("links", [])]
    best_level = min(levels, key=lambda x: LEVEL_RANK.get(x, 5)) if levels else None
    srcs = c.get("sources", [])
    latest = max((_date(s.get("source_publication_date")) or _date(s.get("extracted_at")) for s in srcs), default=None,
                 key=lambda d: d or datetime.min.replace(tzinfo=timezone.utc))

    own = norm(" | ".join([str(fields.get("job_title") or c.get("job_title") or ""), str(fields.get("contact_name") or c.get("contact_name") or ""),
                           str(fields.get("department_label") or "")]
                          + [l.get("evidence_text") or "" for l in c.get("links", []) if l.get("evidence_level") in ("line", "near", "heading", "registry")]))
    words = ROLE_WORDS.get(role)
    explicit = bool(o.get("role")) or (bool(words.search(own)) if words else False) or bool(words and words.search((email or "").upper()))
    mismatch = None
    dm = DEPUTY.search(norm(str(fields.get("job_title") or c.get("job_title") or "")) or own[:200])
    if dm and role in ("SPORTS", "DEPUTY_MAYOR_SPORTS", "TECHNICAL_SERVICES", "DEPUTY_MAYOR_TECHNICAL", "SPORTS_FACILITIES") and not o.get("role"):
        portfolio = dm.group(1)
        if words and not words.search(portfolio):
            mismatch = "Αντιδήμαρχος άλλου τομέα: " + portfolio.strip().title()[:60]
    if (not mismatch and not o.get("role") and role in ("SPORTS", "DEPUTY_MAYOR_SPORTS", "TECHNICAL_SERVICES", "DEPUTY_MAYOR_TECHNICAL",
                                                       "SPORTS_FACILITIES") and OTHER_PORTFOLIO.search(local)
            and not (words and (words.search(local.upper()) or words.search(own)))):
        # (one office holder can carry several portfolios: if the contact's own source text names this role, it is not a mismatch)
        mismatch = "Το όνομα της διεύθυνσης δείχνει άλλο τομέα (" + local + "@)"
    third = rel_domain in ("FREEMAIL", "OTHER", "NONE") and bool(THIRD_PARTY.search(own)) and not o.get("status") in ACTIVE_STATES
    if rel_domain == "FREEMAIL" and re.search(r"[a-z]+[._][a-z]+", local) and not re.search(r"dimos|dhmos|mayor|patras|ant|gram", local):
        personal = True
    institutional = rel_domain == "OFFICIAL" and not personal

    # ---- supplier / third party detection
    sup: list[str] = []
    ev_sources = " ".join(norm(s.get("evidence_text")) for s in srcs)
    if rel_domain == "OTHER":
        sup.append(f"Διεύθυνση εκτός domain του δήμου ({host_of(email)})")
        if SUPPLIER_WORDS.search(ev_sources):
            sup.append("Εμφανίζεται σε τμήμα «ΠΡΟΣ / ΑΝΑΔΟΧΟΣ / οικονομικός φορέας»")
    if rel_domain in ("OTHER", "FREEMAIL") and any(s.get("source_type") in ("KIMDIS", "PDF") for s in srcs) and SUPPLIER_WORDS.search(ev_sources):
        if "Εμφανίζεται σε τμήμα «ΠΡΟΣ / ΑΝΑΔΟΧΟΣ / οικονομικός φορέας»" not in sup:
            sup.append("Εμφανίζεται σε τμήμα «ΠΡΟΣ / ΑΝΑΔΟΧΟΣ / οικονομικός φορέας»")
    supplier = rel_domain == "OTHER" and bool(sup)

    # ---- data confidence
    conf = int(c.get("confidence_score") or 0)
    cr = [f"Βαθμός μηχανής ανακάλυψης {conf}"]
    status = c.get("verification_status")
    if rel_domain == "OFFICIAL":
        conf += 5; cr.append("+5 επίσημο domain του δήμου")
    elif rel_domain == "FREEMAIL":
        conf -= 20; cr.append("−20 δωρεάν πάροχος email (gmail, yahoo…)")
    elif rel_domain == "SHARED_PUBLIC":
        conf -= 5; cr.append("−5 κοινή κρατική διεύθυνση (π.χ. ΚΕΠ)")
    elif rel_domain == "OTHER":
        conf -= 30; cr.append("−30 διεύθυνση τρίτου (όχι του δήμου)")
    if len({s["source_url"] for s in srcs}) > 1:
        conf += 5; cr.append("+5 εμφανίζεται σε περισσότερες πηγές")
    if latest and (now - latest).days > 365:
        conf -= 10; cr.append("−10 πηγή παλαιότερη του έτους")
    if status == "INVALID":
        conf = min(conf, 5); cr.append("Άκυρη κατά τον έλεγχο της μηχανής")
    if status == "STALE":
        conf -= 15; cr.append("−15 δεν εμφανίζεται πλέον στην πηγή")
    if c.get("manually_verified"):
        conf = 100; cr.append("Επαληθευμένη από άνθρωπο (βάση δήμων)")
    st = o.get("status")
    if st in ACTIVE_STATES:
        conf = 100; cr.append("Επιβεβαιώθηκε χειροκίνητα στο LEDit Radar" if st == "CONFIRMED" else "Διορθώθηκε χειροκίνητα στο LEDit Radar")
    elif st == "REJECTED":
        conf = 0; cr.append("Απορρίφθηκε χειροκίνητα")
    elif st == "OUTDATED":
        conf = min(conf, 15); cr.append("Σημειώθηκε ως παλιά")
    conf = max(0, min(100, conf))

    # ---- commercial relevance
    rel = ROLE[role]["base"]
    rr = [f"{ROLE[role]['label']}: {ROLE[role]['base']}"]
    if len(roles) > 1 and ROLE[roles[1]]["tier"] == 1 and role != roles[1]:
        rel += 3; rr.append("+3 εξυπηρετεί και άλλο κύριο τμήμα")
    if personal:
        rel -= 10; rr.append("−10 προσωπική διεύθυνση υπαλλήλου (προτιμώνται θεσμικές)")
    if not email:
        rel -= 15; rr.append("−15 μόνο τηλέφωνο")
    if rel_domain == "FREEMAIL":
        rel -= 15; rr.append("−15 δωρεάν πάροχος email")
    if rel_domain == "SHARED_PUBLIC":
        rel -= 20; rr.append("−20 κοινή διεύθυνση, όχι του δήμου")
    if not explicit and role not in ("OTHER",):
        rel -= 12; rr.append("−12 το τμήμα δεν αναφέρεται ρητά δίπλα στην επαφή")
    if mismatch:
        rel -= 30; rr.append("−30 " + mismatch)
    if third:
        rel = min(rel, 10); rr.append("Σύλλογος ή τρίτος φορέας, όχι υπηρεσία του δήμου")
    if supplier:
        rel = 0; rr.append("0 πιθανή επαφή προμηθευτή")
    if o.get("do_not_contact") or c.get("do_not_contact"):
        rel = 0; rr.append("0 «να μη γίνει επικοινωνία»")
    if st in BLOCKED_STATES:
        rel = 0; rr.append("0 απορρίφθηκε / παλιά")
    rel = max(0, min(100, rel))

    hint = local_hint(email)
    disagree = bool(hint and hint != role and not (hint == "SPORTS" and role in ("SPORTS_FACILITIES", "DEPUTY_MAYOR_SPORTS"))
                    and not (hint == "TECHNICAL_SERVICES" and role in ("DEPUTY_MAYOR_TECHNICAL", "MUNICIPAL_WORKS"))
                    and hint not in roles)
    return Intel(key=contact_key(c), roles=roles, role=role, tier=ROLE[role]["tier"], relevance=rel, relevance_reasons=rr,
                 confidence=conf, confidence_reasons=cr, domain=rel_domain, personal=personal,
                 supplier_suspect=supplier, supplier_reasons=sup,
                 shared_phone_with=max(0, phone_counts.get((c["municipality_id"], c.get("normalized_phone")), 1) - 1) if c.get("normalized_phone") else 0,
                 hint_disagrees=disagree, explicit=explicit, third_party=third, role_mismatch=mismatch,
                 institutional=institutional, evidence_level=best_level, latest_source=latest.isoformat() if latest else None)


# ------------------------------------------------------------------ recommendations

def eligible(c: dict) -> bool:
    i = c["intel"]
    o = c.get("overlay") or {}
    return (not i["supplier_suspect"] and not i["third_party"] and not i.get("role_mismatch") and i["relevance"] > 0 and o.get("status") not in BLOCKED_STATES
            and c.get("verification_status") not in ("INVALID", "SUPPRESSED") and not c.get("do_not_contact")
            and not o.get("do_not_contact") and bool(c.get("email") or c.get("phone")))


RELATED_HINT = {"SPORTS_FACILITIES": "SPORTS", "DEPUTY_MAYOR_SPORTS": "SPORTS", "DEPUTY_MAYOR_TECHNICAL": "TECHNICAL_SERVICES",
                "MUNICIPAL_WORKS": "TECHNICAL_SERVICES"}


def role_mailbox(c: dict, role: str | None) -> bool:
    """The address itself names the role (protokollo@, promithies@, texniki@): the department's own central mailbox
    beats a sub-desk that only appears under the same heading (e.g. dpa@, poleodomia@ listed as protocol)."""
    if not role or not c.get("email"):
        return False
    hint = local_hint(c["email"])
    return hint is not None and hint in (role, RELATED_HINT.get(role))


def rank_key(c: dict, role: str | None = None) -> tuple:
    """Lower sorts first. Order requested: institutional e-mail, explicit department, recent official source,
    confidence, manual confirmation."""
    i = c["intel"]
    institutional = i["institutional"]
    manual = bool(c.get("manually_verified")) or (c.get("overlay") or {}).get("status") in ACTIVE_STATES
    latest = i.get("latest_source") or ""
    return (not institutional, not c.get("email"), bool(i.get("role_mismatch")), not role_mailbox(c, role), not i["explicit"],
            LEVEL_RANK.get(i.get("evidence_level"), 5),
            -(int(latest[:4]) * 12 + int(latest[5:7])) if latest else 0, -i["confidence"], not manual)


def recommend(contacts: list[dict], preferred: dict[str, str]) -> dict:
    """Per role: primary + up to 3 alternatives (distinct e-mails). A user's preferred contact always comes first."""
    out = {}
    for role in PRIMARY + SECONDARY:
        cands = [c for c in contacts if role in c["intel"]["roles"] and eligible(c)]
        cands.sort(key=lambda c: rank_key(c, role))
        pref = preferred.get(role)
        if pref:
            cands.sort(key=lambda c: c["key"] != pref)
        seen, pick = set(), []
        for c in cands:
            ident = c.get("email") or c.get("phone")
            if ident in seen:
                continue
            seen.add(ident)
            pick.append(c["key"])
        out[role] = {"primary": pick[0] if pick else None, "alternatives": pick[1:4], "preferred": pref,
                     "candidates": len(pick)}
    return out
