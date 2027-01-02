"""Which department does a contact belong to? Rules on normalised text, from the strongest evidence to the weakest."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .models import DEPARTMENT_TYPES
from .normalizer import norm

# Order matters: the first rule that matches a text wins (specific before general).
RULES: list[tuple[str, re.Pattern]] = [(t, re.compile(p)) for t, p in [
    ("DEPUTY_MAYOR_SPORTS", r"ΑΝΤΙΔΗΜΑΡΧ.*ΑΘΛΗΤ|ΕΝΤΕΤΑΛΜΕΝ\w* (?:ΔΗΜΟΤΙΚ\w* )?ΣΥΜΒΟΥΛ.*ΑΘΛΗΤ"),
    ("PROCUREMENT", r"\bΠΡΟΜΗΘΕΙ(?:ΩΝ|ΕΣ)\b|ΔΗΜΟΣΙ\w+ ΣΥΜΒΑΣ|"  # not 'της προμήθειας': that is one purchase
                    r"\b(?:ΤΜΗΜΑ|ΓΡΑΦΕΙΟ|ΑΥΤΟΤΕΛΕΣ)\b.*\b(?:ΠΡΟΜΗΘΕΙ|ΔΙΑΓΩΝΙΣΜ|ΔΙΑΚΗΡΥΞ)"),
    ("PROTOCOL", r"\bΠΡΩΤΟΚΟΛΛ|ΚΕΝΤΡΙΚ\w+ ΓΡΑΜΜΑΤ"),
    ("SPORTS_FACILITIES", r"ΑΘΛΗΤΙΚ\w+ (?:\w+ )?(?:ΕΓΚΑΤΑΣΤΑΣ|ΧΩΡ|ΚΕΝΤΡ)|\bΓΥΜΝΑΣΤΗΡΙ|\bΚΟΛΥΜΒΗΤΗΡΙ|\bΓΗΠΕΔ|"
                          r"\bΕΘΝΙΚ\w+ ΣΤΑΔΙ|\bΔΗΜΟΤΙΚ\w+ ΣΤΑΔΙ"),
    ("CULTURE_AND_SPORTS", r"ΠΟΛΙΤΙΣΜ.*ΑΘΛΗΤ|ΑΘΛΗΤ.*ΠΟΛΙΤΙΣΜ"),
    ("SPORTS", r"\bΑΘΛΗΤΙΣΜ|\bΑΘΛΗΤΙΚ"),
    ("TECHNICAL_SERVICES", r"ΤΕΧΝΙΚ\w+ (?:\w+ )?(?:ΥΠΗΡΕΣΙ|ΕΡΓ|ΜΕΛΕΤ)|\b(?:Δ ?ΝΣΗ|ΔΙΕΥΘΥΝΣΗ|ΤΜΗΜΑ) ΕΡΓΩΝ|ΗΛΕΚΤΡΟΜΗΧΑΝΟΛΟΓΙΚ|"
                           r"ΣΥΓΚΟΙΝΩΝΙΑΚ\w+ ΕΡΓ|ΚΤΙΡΙΑΚ\w+ ΕΡΓ"),
    ("MAYOR_OFFICE", r"(?<!ΑΝΑΠΛΗΡΩΤΗΣ )(?<!ΑΝΑΠΛΗΡΩΤΡΙΑ )\bΔΗΜΑΡΧ(?:ΟΣ|ΟΥ|Ο|Ε)\b"),
    ("EDUCATION", r"\bΠΑΙΔΕΙ|\bΕΚΠΑΙΔΕΥΣ|\bΣΧΟΛΙΚ|\bΣΧΟΛΕΙ|ΔΙΑ ΒΙΟΥ ΜΑΘΗΣ|ΠΑΙΔΙΚ\w+ ΣΤΑΘΜ"),
    ("FINANCIAL_SERVICES", r"\bΟΙΚΟΝΟΜΙΚ|\bΛΟΓΙΣΤΗΡΙ|\bΤΑΜΕΙ|\bΤΑΜΕΙΑΚ|\bΕΣΟΔ|\bΠΡΟΥΠΟΛΟΓΙΣΜ"),
    ("ADMINISTRATION", r"\bΔΙΟΙΚΗΤΙΚ|ΑΝΘΡΩΠΙΝ\w+ (?:ΔΥΝΑΜΙΚ|ΠΟΡ)|\bΠΡΟΣΩΠΙΚ|\bΓΡΑΜΜΑΤΕΙ|ΔΗΜΟΤΟΛΟΓΙ|ΛΗΞΙΑΡΧ|ΔΗΜΟΤΙΚ\w+ ΚΑΤΑΣΤΑΣ"),
    ("GENERAL", r"ΤΗΛΕΦΩΝΙΚ\w+ ΚΕΝΤΡ|ΓΕΝΙΚ\w+ (?:ΠΛΗΡΟΦΟΡΙ|ΕΠΙΚΟΙΝΩΝΙ)|ΕΞΥΠΗΡΕΤΗΣ\w+ (?:ΤΟΥ )?(?:ΠΟΛΙΤ|ΔΗΜΟΤ)"),
    ("OTHER", r"\b(?:ΤΜΗΜΑ|ΔΙΕΥΘΥΝΣΗ|ΓΡΑΦΕΙΟ|ΑΥΤΟΤΕΛΕΣ|ΑΝΤΙΔΗΜΑΡΧ\w+|ΥΠΗΡΕΣΙΑ|ΚΕΠ|ΚΑΠΗ|ΒΙΒΛΙΟΘΗΚ\w+)\b"),
]]
# Weak hint: the part before the @ of an address.
LOCAL_RULES = [(t, re.compile(p)) for t, p in [
    ("PROCUREMENT", r"prom[ih]?ith|promhth|prokir|diagonism|procure|supplies"),
    ("PROTOCOL", r"proto[ck]ol|kentrik\w*gram"),
    ("SPORTS", r"ath?lit|athlht|sport"),
    ("TECHNICAL_SERVICES", r"te[xc]h?ni[kc]|texn|^ty(?:pd|dk)?$|^dty|erga$"),
    ("MAYOR_OFFICE", r"^(?:dimar[xc]h?|dhmar[xc]h?|mayor|gr\w*dimar)"),
    ("EDUCATION", r"paideia|sxol|schol"),
    ("FINANCIAL_SERVICES", r"oikonom|logist|tameio|esod"),
    ("ADMINISTRATION", r"dioikit|prosopik|gram+at|dimotolog"),
    ("GENERAL", r"^(?:info|dimos|dhmos|contact|epikoinonia|mail|municipality|webmaster)"),
]]
LEVELS = ("line", "near", "heading", "email", "page")  # strongest first
# When one line names several departments, the most relevant one is the primary.
RANK = {t: i for i, t in enumerate(("PROTOCOL", "PROCUREMENT", "SPORTS", "TECHNICAL_SERVICES", "DEPUTY_MAYOR_SPORTS",
                                    "SPORTS_FACILITIES", "CULTURE_AND_SPORTS", "MAYOR_OFFICE", "FINANCIAL_SERVICES",
                                    "ADMINISTRATION", "EDUCATION", "GENERAL", "OTHER", "UNKNOWN"))}
assert set(RANK) == set(DEPARTMENT_TYPES)


@dataclass(frozen=True)
class Classification:
    department: str
    level: str      # which kind of evidence decided it
    evidence: str   # the text that matched


_STAFF_CATEGORY = re.compile(r"\b(?:ΠΕ|ΤΕ|ΔΕ|ΥΕ) ?\d* ΔΙΟΙΚΗΤΙΚ\w+(?: ΟΙΚΟΝΟΜΙΚ\w+)?")  # an employee's grade, not a unit


def match_text(text: str | None) -> str | None:
    n = _STAFF_CATEGORY.sub(" ", norm(text))
    return next((t for t, rx in RULES if rx.search(n)), None) if n else None


UNIT = re.compile(r"^(?:\W|\d)*(?:ΑΥΤΟΤΕΛΕΣ|ΤΜΗΜΑ|ΔΙΕΥΘΥΝΣΗ|Δ ?ΝΣΗ|ΓΡΑΦΕΙΟ|ΓΡΑΜΜΑΤΕΙΑ|ΥΠΗΡΕΣΙΑ|ΑΝΤΙΔΗΜΑΡΧ\w+|ΕΝΤΕΤΑΛΜΕΝ\w+|"
                  r"ΑΝΑΠΛΗΡΩΤ\w+ ΔΗΜΑΡΧ\w+|ΙΔΙΑΙΤΕΡΟ|ΚΕΠ|ΚΑΠΗ)\b")
_ADDRESS = re.compile(r"^(?:ΤΑΧ\w* )?(?:ΔΙΕΥΘΥΝΣΗ|Δ ?ΝΣΗ) .*\d|^ΤΑΧ|\bΤ ?Κ ?\d|^ΩΡΕΣ|^ΟΔΟΣ")
# "Βησσαρίων ΜΠΟΝΙΑΣ Πρωτόκολλο 2414..." in a directory: an entry of its own, with its own phone.
_PERSON_ROW = re.compile(r"^[Α-ΩΆΈΉΊΌΎΏ][α-ωάέήίόύώϊϋΐΰς]+ [Α-ΩΆΈΉΊΌΎΏ\-]{4,}\b.*\d{3}")
MAX_LABEL = 110  # longer lines are sentences that mention departments, not names of one


def pick_label(lines: list[str]) -> str:
    """The line above an address that names its unit; lines = nearest first. The nearest 'Τμήμα ...' wins, then the
    nearest other text that says something. Street addresses and long sentences do not count."""
    useful = [t for t in lines if t and len(t) <= MAX_LABEL and not (_ADDRESS.search(norm(t)) and "|" not in t)
              and not _PERSON_ROW.match(t)]
    return next((t for t in useful if UNIT.search(norm(t))), None) or next((t for t in useful if match_text(t)), "")


def match_local(email: str | None) -> str | None:
    local = (email or "").split("@")[0].lower()
    return next((t for t, rx in LOCAL_RULES if rx.search(local)), None) if local else None


def classify(contexts: dict[str, str | None], email: str | None = None) -> Classification:
    """contexts: {'line': ..., 'near': ..., 'heading': ..., 'page': ...}. The address is used only when the text
    around it says nothing; a vague 'some department' (OTHER) does not hide a precise weaker hint."""
    fallback = None
    for level in LEVELS:
        text = email if level == "email" else contexts.get(level)
        dep = match_local(email) if level == "email" else match_text(text)
        if dep is None:
            continue
        c = Classification(dep, level, " ".join((text or "").split())[:500])
        if dep != "OTHER":
            return fallback if fallback and level == "page" else c
        fallback = fallback or c
    return fallback or Classification("UNKNOWN", "page", " ".join((contexts.get("line") or "").split())[:500])
