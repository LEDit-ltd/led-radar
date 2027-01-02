"""Greek text, organisation-name, e-mail and phone normalisation."""
from __future__ import annotations

import re
import unicodedata

import phonenumbers

_LOOKALIKE = str.maketrans("ABEHIKMNOPTXYZ", "ΑΒΕΗΙΚΜΝΟΡΤΧΥΖ")  # Latin capitals typed inside Greek words
_GREEK = re.compile(r"[Α-Ω]")


def fold(s: str | None) -> str:
    """Upper case, no accents, single spaces, lookalike Latin letters fixed. Punctuation is kept."""
    s = unicodedata.normalize("NFD", unicodedata.normalize("NFKC", s or ""))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").upper().replace("\u200b", "").replace("\u00ad", "")
    return " ".join(w.translate(_LOOKALIKE) if _GREEK.search(w) and "@" not in w else w for w in s.split())


def norm(s: str | None) -> str:
    """fold() with punctuation turned into spaces: the form used for comparisons."""
    return " ".join(re.sub(r"[\W_]+", " ", fold(s)).split())


_PREFIX = re.compile(r"^(?:ΔΗΜΟΣ|ΔΗΜΟΥ|ΔΗΜΟ)\s+(?=\S)")
# Bodies that belong to a municipality but are separate legal entities.
SEPARATE_ENTITY = re.compile(
    r"\bΔ ?Ε ?Υ ?Α\w*\b|ΔΗΜΟΤΙΚ\w+ (?:\w+ )?ΕΠΙΧΕΙΡΗΣ|ΚΟΙΝΩΦΕΛ|\bΝ ?Π ?[ΔΙ] ?Δ\b|ΝΟΜΙΚ\w+ ΠΡΟΣΩΠ|"
    r"(?:ΑΘΛΗΤΙΚ|ΠΟΛΙΤΙΣΤΙΚ|ΝΕΟΛΑΙΑΣ|ΠΡΟΣΧΟΛΙΚ|ΠΑΙΔΙΚ)\w* (?:\w+ ){0,4}ΟΡΓΑΝΙΣΜ|ΟΡΓΑΝΙΣΜ\w+ (?:\w+ ){0,4}"
    r"(?:ΑΘΛΗΤ|ΠΟΛΙΤΙΣ|ΝΕΟΛΑΙ|ΠΑΙΔΙΚ|ΠΡΟΣΧΟΛ)|\bΟ ?Π ?Α ?Ν\w*\b|\bΟ ?Π ?Α ?Α ?Π\b|ΑΝΑΠΤΥΞΙΑΚ\w+ (?:ΕΤΑΙΡ|ΟΡΓΑΝΙΣΜ)|"
    r"ΣΧΟΛΙΚ\w+ ΕΠΙΤΡΟΠ|ΛΙΜΕΝΙΚ\w+ ΤΑΜΕΙ|ΣΥΝΔΕΣΜΟΣ|ΠΕΡΙΦΕΡΕΙΑ |ΜΟΝΟΠΡΟΣΩΠ")


# Bodies that municipal pages list for the citizens' convenience (courts, tax office, clubs): not the municipality.
EXTERNAL_BODY = re.compile(
    r"\bΕ ?Φ ?Κ ?Α\b|ΕΝΙΑΙΟΣ ΦΟΡΕΑΣ|\bΣΥΛΛΟΓ(?:ΟΣ|ΟΙ|ΟΥ|ΟΥΣ|ΩΝ)\b|\bΣΩΜΑΤΕΙ|ΔΙΚΑΣΤ(?:ΗΡ|ΙΚ)|\bΕΦΕΤΕΙ|(?:ΕΙΡΗΝΟ|ΠΡΩΤΟ)ΔΙΚΕΙ|"
    r"\bΔ ?Ο ?Υ\b|ΑΣΤΥΝΟΜΙΚ\w+ ΤΜΗΜ|\bΝΟΣΟΚΟΜΕΙ|\bΥΠΟΥΡΓΕΙ|\bΕΥΔΑΠ\b|\bΔΕΔΔΗΕ\b|\bΔΥΠΑ\b|\bΟΑΕΔ\b")


# The entity's own address, on a page that may not name it next to every address.
_SEPARATE_LOCAL = re.compile(r"^(?:opaap|opan(?!\w*\d)|deya|npdd|npid)")


def is_separate_address(email: str | None) -> bool:
    return bool(_SEPARATE_LOCAL.match((email or "").lower()))


def is_external_body(s: str | None) -> bool:
    return bool(EXTERNAL_BODY.search(norm(s)))


def is_separate_entity(s: str | None) -> bool:
    return bool(SEPARATE_ENTITY.search(norm(s) + " "))


def municipality_key(name: str | None) -> str:
    """'Δήμος Ιλίου', 'ΔΗΜΟΥ ΙΛΙΟΥ' and 'ΙΛΙΟΥ' -> 'ΙΛΙΟΥ'. Connectives are dropped ('Α - Β' = 'Α ΚΑΙ Β')."""
    n = _PREFIX.sub("", norm(re.sub(r"\(.*?\)", " ", name or "")))
    return " ".join(w for w in n.split() if w != "ΚΑΙ")


def looks_like_municipality(name: str | None) -> bool:
    return bool(_PREFIX.match(norm(name))) and not is_separate_entity(name)


def normalize_email(s: str | None) -> str | None:
    s = (s or "").strip().strip(".,;:<>()[]'\"").lower()
    return s if s.count("@") == 1 else None


def normalize_phone(s: str | None) -> str | None:
    """Greek landline / mobile / service number in E.164 form, or None."""
    try:
        p = phonenumbers.parse(s or "", "GR")
    except phonenumbers.NumberParseException:
        return None
    if p.country_code != 30 or not phonenumbers.is_valid_number(p):
        return None
    return phonenumbers.format_number(p, phonenumbers.PhoneNumberFormat.E164)
