"""Find e-mails and phones in a page or PDF, each with the text that tells whose they are.

Pages are first flattened into lines (a table row is one line), so HTML and PDF share the same logic.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from urllib.parse import unquote

from bs4 import BeautifulSoup, NavigableString, Tag

from .department_classifier import MAX_LABEL, Classification, classify, match_local, match_text, pick_label
from .models import PRIORITY_TYPES
from .normalizer import fold, is_external_body, is_separate_address, is_separate_entity, normalize_email, normalize_phone

EMAIL_RE = re.compile(r"(?<![\w.%+\-@])[A-Za-z0-9][A-Za-z0-9._%+\-]*@[A-Za-z0-9](?:[A-Za-z0-9\-]*\.)+[A-Za-z]{2,}(?![\w@])")
_AT = re.compile(r"\s*[\[({]\s*(?:at|παπάκι|παπακι|@)\s*[\])}]\s*", re.I)
_DOT = re.compile(r"\s*[\[({]\s*(?:dot|τελεία|τελεια|\.)\s*[\])}]\s*", re.I)
# The lookahead keeps dates such as "27/11/2026 12:00" from being read as numbers.
PHONE_RE = re.compile(r"(?<![\d/])(?!\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4})(?:(?:\+|00)30[\s.\-]?)?(?:2\d|69|80)(?:[\s.\-/]{0,2}\d){8}(?!\d)")
_ROLE = re.compile(r"(?:Αναπληρ\w+ )?(?:Προϊστ[άα]μεν\w+|Προιστ[άα]μεν\w+|Διευθυντ\w+|Διευθ[ύυ]ντρια|Αντιδ[ήη]μαρχο\w*|"
                   r"Αρμ[όο]δι\w+ υπ[άα]λληλο\w*|Υπε[ύυ]θυν\w+)[^|,;:\d@\n]{0,80}", re.I)
_PERSONAL = re.compile(r"^(?:[a-z]{1,2}[._\-]?[a-z]{5,}|[a-z]{3,}[._\-][a-z]{4,})\d*$")
_FILE_TLD = re.compile(r"\.(?:png|jpe?g|gif|webp|svg|css|js|pdf)$", re.I)
_BLOCK = {"p", "div", "li", "ul", "ol", "dl", "dt", "dd", "section", "article", "header", "footer", "nav", "aside",
          "main", "table", "tbody", "thead", "tfoot", "tr", "address", "blockquote", "figure", "figcaption", "form",
          "fieldset", "h1", "h2", "h3", "h4", "h5", "h6", "body", "br", "hr", "details", "summary", "pre", "td", "th"}
_SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "select", "option", "head"}
MAX_NEAR = 4  # lines above an address that may describe it
_LETTERHEAD = re.compile(r"^(?:ΤΜΗΜΑ|Δ\s?/\s?ΝΣΗ|ΔΙΕΥΘΥΝΣΗ(?!\s*:?\s*\d)|ΓΡΑΦΕΙΟ|ΑΥΤΟΤΕΛΕΣ|ΥΠΗΡΕΣΙΑ)\b")


@dataclass
class Line:
    text: str
    heading: bool = False


@dataclass
class Document:
    url: str
    kind: str                # HTML / PDF / KIMDIS
    title: str
    lines: list[Line]
    published: datetime | None = None
    protected_emails: int = 0  # addresses hidden by an anti-harvesting script: counted, never decoded


@dataclass
class Hit:
    """One sighting of a contact in one document."""
    email: str | None
    phone: str | None
    phone_raw: str | None
    dep: Classification
    source_url: str
    source_type: str
    source_title: str
    evidence: str
    published: datetime | None = None
    job_title: str | None = None
    contact_type: str = "UNKNOWN"
    separate_entity: bool = False
    addressee: bool = False      # in the block naming the supplier an invitation is sent to
    person: str | None = None    # public professional name given next to the contact
    external: bool = False       # listed by the municipality, but belongs to a court, club, ministry...


# ---------------------------------------------------------------- flattening

def html_document(html: str | bytes, url: str, published: datetime | None = None) -> Document:
    soup = BeautifulSoup(html, "lxml")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    h1 = soup.find("h1")
    if h1 and h1.get_text(strip=True) and h1.get_text(" ", strip=True) not in title:
        title = f"{h1.get_text(' ', strip=True)} · {title}"
    if published is None:
        meta = soup.find("meta", attrs={"property": ["article:modified_time", "article:published_time"]})
        published = parse_date(meta.get("content")) if meta else None
    protected = len(soup.select("[data-cfemail]")) + html_count(html, "addy_text")
    out: list[Line] = []
    _walk(soup.body or soup, out, [])
    return Document(url, "HTML", title[:300], [ln for ln in out if ln.text], published, protected)


def html_count(html: str | bytes, word: str) -> int:
    return html.count(word.encode() if isinstance(html, bytes) else word)


def parse_date(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat((s or "").replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _inline(node: Tag) -> str:
    """Text of a node; the target of mailto:/tel: links is added when the visible text lacks it."""
    parts = []
    for c in node.children:
        if isinstance(c, NavigableString):
            if type(c) is NavigableString:
                parts.append(str(c))
        elif isinstance(c, Tag) and c.name not in _SKIP:
            parts.append(_link_text(c, _inline(c)) if c.name == "a" else _inline(c))
            if c.name in _BLOCK:
                parts.append(" ")
    return "".join(parts)


def _link_text(a: Tag, text: str) -> str:
    href = (a.get("href") or "").strip()
    if href.lower().startswith("mailto:"):
        for addr in EMAIL_RE.findall(unquote(href[7:]).split("?")[0]):
            if addr.lower() not in text.lower():
                text = f"{text} {addr} "
    elif href.lower().startswith("tel:"):
        n = unquote(href[4:]).strip()
        if normalize_phone(n) and not any(normalize_phone(p) for p in PHONE_RE.findall(text)):
            text = f"{text} {n} "
    return text


def _walk(node: Tag, out: list[Line], buf: list[str]) -> None:
    def flush(heading=False):
        text = " ".join("".join(buf).split())
        buf.clear()
        if text:
            out.append(Line(text, heading))

    for c in node.children:
        if isinstance(c, NavigableString):
            if type(c) is NavigableString:
                buf.append(str(c))
        elif not isinstance(c, Tag) or c.name in _SKIP:
            continue
        elif c.name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            flush()
            buf.append(_inline(c))
            flush(heading=True)
        elif c.name == "tr":
            flush()
            cells = [" ".join(_inline(x).split()) for x in c.find_all(["td", "th"], recursive=False)]
            row = " | ".join(x for x in cells if x)
            if c.find("table") or len(row) > 600:  # layout table, not data
                _walk(c, out, buf)
                flush()
            elif row:
                filled = [x for x in cells if x]
                title_row = len(filled) == 1 and len(row) < 150 and "@" not in row and not PHONE_RE.search(row)
                out.append(Line(row, heading=title_row))
        elif c.name in _BLOCK:
            flush()
            only_bold = c.name == "p" and c.find(["strong", "b"]) is not None
            start = len(out)
            _walk(c, out, buf)
            flush()
            if only_bold and len(out) == start + 1:  # <p><strong>Τμήμα Προμηθειών</strong></p> acts as a heading
                bold = " ".join(" ".join(b.get_text(" ", strip=True) for b in c.find_all(["strong", "b"])).split())
                t = out[start].text
                if len(t) < 150 and len(bold) >= 0.9 * len(t) and "@" not in t and not PHONE_RE.search(t):
                    out[start].heading = True
        else:
            if c.name == "a":
                buf.append(_link_text(c, _inline(c)))
            elif c.find(list(_BLOCK)):
                _walk(c, out, buf)
            else:
                buf.append(_inline(c))
    if node.name == "body":
        flush()


def pdf_document(data: bytes, url: str, title: str = "", published: datetime | None = None,
                 max_pages: int = 15) -> Document:
    from pypdf import PdfReader
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        raise ValueError("password-protected PDF")
    lines = [Line(" ".join(t.split())) for p in reader.pages[:max_pages] for t in (p.extract_text() or "").split("\n")]
    for ln in lines:  # letterhead: "Δ/ΝΣΗ ΟΙΚΟΝΟΜΙΚΩΝ ΥΠΗΡΕΣΙΩΝ", "Τμήμα : Προμηθειών" name the issuing department
        ln.heading = bool(_LETTERHEAD.match(fold(ln.text))) and "@" not in ln.text and len(ln.text) < 140
    if published is None:
        try:
            d = reader.metadata.modification_date or reader.metadata.creation_date
            published = d.replace(tzinfo=None) if d else None
        except Exception:
            published = None
    return Document(url, "PDF", (title or url.rsplit("/", 1)[-1])[:300], [ln for ln in lines if ln.text], published)


# ---------------------------------------------------------------- extraction

def deobfuscate(text: str) -> str:
    """'name [at] dimos [dot] gr' -> 'name@dimos.gr' (only bracketed, human-readable forms)."""
    return _DOT.sub(".", _AT.sub("@", text))


def find_emails(text: str) -> list[tuple[int, int, str]]:
    out = []
    for m in EMAIL_RE.finditer(text):
        e = normalize_email(m.group())
        if e and not _FILE_TLD.search(e):
            out.append((m.start(), m.end(), e))
    return out


def find_phones(text: str) -> list[tuple[str, str]]:
    """[(E.164, as written)], fax numbers excluded."""
    out = []
    for m in PHONE_RE.finditer(text):
        before = fold(text[max(0, m.start() - 14):m.start()])
        n = normalize_phone(m.group())
        if n and not re.search(r"(FAX|ΦΑΞ|ΤΗΛΕΟΜΟΙΟΤΥΠ\w*|F)\W*$", before) and n not in [x for x, _ in out]:
            out.append((n, m.group().strip()))
    return out


_FIRST_NAMES = re.compile(
    r"^(?:ΑΓΓΕΛ|ΑΘΑΝΑΣ|ΑΙΚΑΤΕΡΙΝ|ΑΛΕΞΑΝΔΡ|ΑΝΑΣΤΑΣ|ΑΝΔΡΕ|ΑΝΝΑ|ΑΝΤΩΝ|ΑΠΟΣΤΟΛ|ΑΡΓΥΡ|ΑΡΤΕΜ|ΑΣΗΜ|ΒΑΣΙΛ|ΒΑΣΩ|ΒΑΣΣ|ΒΙΚΥ|"
    r"ΓΕΩΡΓΙ|ΓΙΑΝΝ|ΓΙΩΡΓ|ΔΕΣΠΟΙΝ|ΔΗΜΗΤΡ|ΔΙΟΝΥΣ|ΕΙΡΗΝ|ΕΛΕΝ|ΕΛΕΥΘΕΡΙ|ΕΛΙΝ|ΕΥΑ|ΕΥΑΓΓΕΛ|ΖΩΗ|ΗΛΙΑ|ΘΕΟΔΩΡ|ΘΩΜΑ|ΙΩΑΝΝ|"
    r"ΚΑΛΛΙΟΠ|ΚΑΤΕΡΙΝ|ΚΩΝΣΤΑΝΤΙΝ|ΚΩΣΤΑ|ΛΕΩΝΙΔ|ΛΥΚΟΥΡΓ|ΜΑΝΟΛ|ΜΑΡΙΑ|ΜΑΡΙΝ|ΜΙΧΑΗΛ|ΜΙΧΑΛ|ΝΙΚΟ|ΝΙΚΗ|ΠΑΝΑΓΙΩΤ|ΠΑΡΑΣΚΕΥ|ΠΑΥΛ|ΠΕΤΡ|"
    r"ΣΟΦΙΑ|ΣΠΥΡ|ΣΤΑΜΑΤ|ΣΤΑΥΡ|ΣΤΕΛΙ|ΣΤΕΡΓΙ|ΣΤΕΦΑΝ|ΣΤΥΛΙΑΝ|ΣΩΤΗΡ|ΦΩΤ|ΧΑΡΑΛΑΜΠ|ΧΑΡ|ΧΡΗΣΤ|ΧΡΙΣΤ|ΧΡΥΣ)[Α-Ω]{0,6}$")
_SOUNDS = {"ΜΠ": "b", "ΝΤ": "d", "ΓΚ": "g", "Β": "b", "Γ": "g", "Δ": "d", "Ζ": "z", "Θ": "t", "Κ": "k", "Λ": "l", "Μ": "m",
           "Ν": "n", "Π": "p", "Ρ": "r", "Σ": "s", "Τ": "t", "Φ": "f", "Ψ": "ps"}  # χ, ξ, η are written in many ways


def _skeleton(word: str) -> str:
    """Consonants only, the same for 'Μπέτσης' and 'betsis'."""
    if re.search(r"[Α-Ω]", word):
        out = re.sub("|".join(_SOUNDS), lambda m: _SOUNDS[m.group()], word)
    else:
        out = word.lower().replace("mp", "b").replace("nt", "d").replace("gk", "g").replace("th", "t").replace("ph", "f")
        out = out.replace("v", "b").replace("c", "k")
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[^bgdzklmnprstf]", "", out))


def has_person(text: str | None) -> list[str]:
    """Words next to a common first name: probable surnames."""
    w = re.findall(r"[Α-Ω]{3,}(?:-[Α-Ω]{3,})?", fold(text or ""))
    return [part for i, x in enumerate(w) if _FIRST_NAMES.match(x) for j in (i - 1, i + 1) if 0 <= j < len(w)
            for part in w[j].split("-") if len(part) > 3]


_SURNAME = re.compile(r"[a-z]{3,}(?:ak[ih]s?|opoulo[su]|idis|idou|iad[ih]s|iadou|oglou)$")


def contact_type(email: str | None, context: str = "", person: str | None = None) -> str:
    """INDIVIDUAL when the address has the shape of a person's, or carries a surname printed next to it."""
    if not email:
        return "INSTITUTIONAL"
    local = email.split("@")[0]
    if match_local(email):
        return "INSTITUTIONAL"
    if (_PERSONAL.match(local) and re.search(r"[._\-]", local)) or re.match(
            r"^(?:[a-z]{4,}[._\-][a-z]|[a-z]\.[a-z]{4,})$", local) or _SURNAME.search(local):
        return "INDIVIDUAL"
    mine = _skeleton(re.sub(r"[^a-z]", "", local))
    names = has_person(context) + [w for w in re.findall(r"[Α-Ω]{4,}", fold(person or ""))]
    return "INDIVIDUAL" if any(len(k := _skeleton(n)) >= 3 and k in mine for n in names) else "UNKNOWN"


_FIELD_WORDS = re.compile(r"^(?:E?MAIL|FAX|ΤΗΛ\w*|ΦΑΞ|ΠΛΗΡΟΦΟΡ\w*|ΕΠΙΚΟΙΝΩΝ\w*|ΥΠΕΥΘΥΝ\w*|ΟΡΟΦΟΣ|ΔΙΕΥΘΥΝΣΗ|ΗΛΕΚΤΡΟΝΙΚ\w*|"
                          r"ΤΑΧΥΔΡΟΜ\w*|ΙΣΤΟΣΕΛΙΔ\w*|ΟΝΟΜΑ\w*|ΠΡΟΙΣΤΑΜΕΝ\w*)$")


def row_label(text: str) -> str:
    """First cell of a table row when it names something ('Κοινωνικό Φαρμακείο | ...'), not a person or a field."""
    cell = text.split("|")[0].strip() if "|" in text else ""
    words = [w for w in re.findall(r"[Α-ΩA-Z]{4,}", fold(cell)) if not _FIELD_WORDS.match(w)]
    return cell if words and "@" not in cell and not has_person(cell) else ""


def clean_role(m: re.Match | None) -> str | None:
    """The office only: no contact labels, addresses or following text."""
    if m is None:
        return None
    t = re.split(r"\s*(?:·|\||e-?mail|τηλ|διε[ύυ]θυνση\s*:|\bο δημοτικ|\bη δημοτικ|/η\b)", " ".join(m.group().split()), flags=re.I)[0]
    t = t.strip(" .,-–(")
    return t[:200] if " " in t else None  # 'Προϊστάμενος' alone says nothing


def extract(doc: Document) -> list[Hit]:
    lines = [Line(deobfuscate(ln.text), ln.heading) for ln in doc.lines]
    mails = [find_emails(ln.text) for ln in lines]
    zone = addressee_lines(lines, mails)
    # A phone printed in the addressee block is the supplier's, also when the PDF merged it with ours.
    phones = [[] if i in zone else find_phones(ln.text) for i, ln in enumerate(lines)]
    hits: list[Hit] = []
    used_lines: set[int] = set()
    heading = ""
    for i, ln in enumerate(lines):
        if ln.heading and not mails[i]:
            heading = _ADDRESSEE.split(fold(ln.text))[0] if i in zone else ln.text
        prev_end = 0
        for start, end, email in mails[i]:
            segment = ln.text[prev_end:start].strip(" |,;:-–/")
            own = segment if match_text(segment) else ln.text[:mails[i][0][0]][-300:]
            near, near_ids = _above(lines, mails, i)
            prev_end = end
            label = pick_label([lines[j].text for j in near_ids])
            ctx = {"line": own, "near": label, "heading": heading, "page": doc.title if doc.kind == "HTML" else None}
            dep = classify(ctx, email)
            if dep.level in ("heading", "page") and (cell := row_label(ln.text)):
                dep = Classification("OTHER", "line", cell[:500])  # the row names its own, unlisted, service
            tel = (None if i in zone else find_phones(segment)) or phones[i] or \
                next((phones[j] for j in near_ids if phones[j]), None) or _below(lines, mails, phones, i)
            role = clean_role(_ROLE.search(own)) or clean_role(_ROLE.search(near))
            context = " ".join((own, near, ln.text[end:]))
            person = person_name(own) or person_name(near)
            used_lines.update([i, *near_ids])
            evidence = " / ".join(x for x in (heading, near, ln.text) if x)
            hits.append(Hit(email, tel[0][0] if tel else None, tel[0][1] if tel else None, dep, doc.url, doc.kind,
                            doc.title, evidence[-600:], doc.published,
                            role, contact_type(email, context, person),
                            is_separate_entity(" ".join((own, near, heading))) or is_separate_address(email), i in zone,
                            person,
                            is_external_body(" ".join((own, near, heading)))))
    hits += _phone_only(doc, lines, mails, phones, used_lines | zone)
    return hits


# "ΠΡΟΣ: ΓΕΩΡΓΙΟΣ ΑΓΓΕΛΗΣ & ΣΙΑ ΕΕ" - the economic operator an invitation is sent to (never "Προς: Δήμο ...").
_ADDRESSEE = re.compile(r"(?:^|\s)ΠΡΟΣ\s*:?\s+(?!(?:ΤΟ[ΝΥ]?\s+|ΤΗ[ΝΣ]?\s+)?(?:ΔΗΜ|ΠΡΩΤΟΚ|ΥΠΟΒΟΛ))")
_ADDRESS_WORD = re.compile(r"(?:^|\s)(?:ΠΡΟΣ\s*:?\s|Προς\s*:)")  # as a label, not the preposition in a sentence
_COMPANY = re.compile(r"(?:^|\s)(?:Α\.? ?Ε|Ε\.? ?Ε|Ο\.? ?Ε|Ι\.? ?Κ\.? ?Ε|Ε\.? ?Π\.? ?Ε|ΑΤΕ|ΑΒΕΕ|ΑΕΒΕ|LTD|S\.?A)\.?(?:\s|$)|"
                      r"&\s*ΣΙΑ|ΚΑΙ ΣΙΑ|ΜΟΝΟΠΡΟΣΩΠ|ΟΙΚΟΝΟΜΙΚ\w* ΦΟΡΕ|ΕΤΑΙΡΕΙ|ΕΤΑΙΡΙ|ΕΠΙΧΕΙΡΗΣ")


def addressee_lines(lines: list[Line], mails) -> set[int]:
    """Lines of the block naming the supplier: from 'ΠΡΟΣ <company>' to its first e-mail, at most 4 lines."""
    zone: set[int] = set()
    for i, ln in enumerate(lines):
        f = fold(ln.text)
        m = _ADDRESSEE.search(f)
        if m and (_COMPANY.search(f[m.end():]) or _ADDRESS_WORD.search(ln.text)):
            for j in range(i, min(len(lines), i + 4)):
                zone.add(j)
                if mails[j]:
                    break
    return zone


_CAP = r"[Α-ΩΆΈΉΊΌΎΏ]"
_LOW = r"[α-ωάέήίόύώϊϋΐΰς]"
_NAME = re.compile(rf"(?:Πληροφορ{_LOW}*|Αρμόδι{_LOW}+(?: υπάλληλος)?|Υπεύθυν{_LOW}+|Αντιδήμαρχο{_LOW}*[^:|@\d]{{0,60}}|"
                   rf"Προϊστάμεν{_LOW}+[^:|@\d]{{0,60}}|Δήμαρχο{_LOW}*)\s*[:–]\s*"
                   rf"((?:{_CAP}{_LOW}*\.?\s*-?\s*){{0,2}}{_CAP}{_LOW}{{2,}})")


def person_name(text: str | None) -> str | None:
    """The name a document gives for a public role ('Πληροφορίες: Π. Χρήστου'); never guessed from an address."""
    m = _NAME.search(text or "")
    return " ".join(m.group(1).split())[:80] if m else None


def _above(lines, mails, i) -> tuple[str, list[int]]:
    """The lines just above, up to the previous address or including the nearest heading."""
    ids = []
    for j in range(i - 1, max(-1, i - 1 - MAX_NEAR), -1):
        if mails[j]:
            break
        ids.append(j)
        if lines[j].heading:
            break
    return " · ".join(lines[j].text[:200] for j in reversed(ids)), ids


def _below(lines, mails, phones, i):
    for j in range(i + 1, min(len(lines), i + 3)):
        if mails[j] or lines[j].heading:
            return None
        if phones[j]:
            return phones[j]
    return None


def _phone_only(doc, lines, mails, phones, used) -> list[Hit]:
    """Phone of a priority department listed without an address (phone directories)."""
    out = []
    heading = ""
    for i, ln in enumerate(lines):
        if ln.heading:
            heading = ln.text
        if not phones[i] or i in used or mails[i] or any(mails[j] for j in range(i, min(len(lines), i + 4))):
            continue
        for level, text in (("line", ln.text), ("near", lines[i - 1].text if i and not phones[i - 1] else "")):
            dep = match_text(text) if len(text) < (200 if level == "line" else MAX_LABEL) else None
            if dep in PRIORITY_TYPES or dep in ("SPORTS_FACILITIES", "DEPUTY_MAYOR_SPORTS"):
                out.append(Hit(None, phones[i][0][0], phones[i][0][1], Classification(dep, level, text[:500]), doc.url,
                               doc.kind, doc.title, text[:600], doc.published, None, "INSTITUTIONAL",
                               is_separate_entity(text),
                               external=is_external_body(" ".join((ln.text, text, heading, doc.title)))))
                break
    return out
