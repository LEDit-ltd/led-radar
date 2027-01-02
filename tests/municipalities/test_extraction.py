"""Whose address is it? Invented municipality and companies; the layout is that of real invitations."""
import pytest

from municipalities import contact_extractor as ce
from municipalities.department_classifier import classify
from municipalities.discovery import select_hits
from municipalities.normalizer import (is_separate_entity, looks_like_municipality, municipality_key, normalize_email,
                                       normalize_phone)

# Two columns of a PDF merged by text extraction: the municipality on the left, the invited supplier on the right.
INVITATION = """ΕΛΛΗΝΙΚΗ ΔΗΜΟΚΡΑΤΙΑ
ΔΗΜΟΣ ΠΑΡΑΔΕΙΓΜΑΤΟΣ
Οι προσφορές υποβάλλονται στο Πρωτόκολλο του Δήμου
ηλεκτρονικά με Εmail στο: grammateia@paradeigma.gr
Δ/ΝΣΗ ΟΙΚΟΝΟΜΙΚΩΝ ΥΠΗΡΕΣΙΩΝ
Τμήμα : Προμηθειών ΠΡΟΣ ΙΩΑΝΝΗΣ ΔΟΚΙΜΟΣ & ΣΙΑ ΕΕ
Ταχ. Δ/νση : Οδού 48-50 ΤΗΛ.: 210.2610000
Τ.Κ. : 131 22 Email: info@supplier-electronics.com
Πληροφορίες : Π. Δοκιμίδης
Τηλέφωνο : 2132030999
Εmail : agores@paradeigma.gr
URL : www.paradeigma.gr"""


def invitation(text=INVITATION, kind="KIMDIS"):
    lines = [ce.Line(t) for t in text.split("\n")]
    for ln in lines:
        ln.heading = bool(ce._LETTERHEAD.match(ce.fold(ln.text))) and "@" not in ln.text
    return ce.Document("https://example.org/26PROC1", kind, "Πρόσκληση", lines)


def test_invitation_keeps_the_authority_and_drops_the_supplier():
    hits, skipped = select_hits([invitation()], {"paradeigma.gr"})
    by = {h.email: h for h in hits}
    assert set(by) == {"grammateia@paradeigma.gr", "agores@paradeigma.gr"}
    assert by["grammateia@paradeigma.gr"].dep.department == "PROTOCOL"
    assert by["agores@paradeigma.gr"].dep.department == "PROCUREMENT"
    assert by["agores@paradeigma.gr"].phone == "+302132030999"
    assert by["agores@paradeigma.gr"].person == "Π. Δοκιμίδης"
    assert "+302102610000" not in {h.phone for h in hits}  # the supplier's phone
    assert skipped["supplier"] == 1


@pytest.mark.parametrize("to", ["ΠΡΟΣ: SUPPLIER ELECTRONICS", "ΠΡΟΣ: ΔΟΚΙΜΟΣ Ι.Κ.Ε.", "Προς: Ιωάννης Δόκιμος & ΣΙΑ ΕΕ"])
def test_supplier_named_in_other_ways(to):
    text = f"Τμήμα Προμηθειών\n{to}\nΤηλ. 210 2610000\nEmail: info@supplier-electronics.com\nEmail: agores@paradeigma.gr"
    hits, _ = select_hits([invitation(text)], {"paradeigma.gr"})
    assert [(h.email, h.phone) for h in hits] == [("agores@paradeigma.gr", None)]


def test_supplier_is_dropped_even_without_an_addressee_block():
    text = "Ο οικονομικός φορέας SUPPLIER ELECTRONICS, τμήμα προμηθειών, email: info@supplier-electronics.com, freemail@gmail.com"
    for kind in ("KIMDIS", "PDF"):
        assert select_hits([invitation(text, kind)], {"paradeigma.gr"})[0] == []


def test_html_table_departments():
    html = """<html><head><title>Επικοινωνία</title></head><body><h1>Τηλεφωνικός κατάλογος</h1><table>
    <tr><td>Τμήμα Πρωτοκόλλου</td><td>210 1234567</td><td>protokollo@paradeigma.gr</td></tr>
    <tr><td>Τμήμα Αθλητισμού</td><td>210 1234568</td><td>sport@paradeigma.gr</td></tr>
    <tr><td>Διεύθυνση Τεχνικών Υπηρεσιών</td><td>210 1234569</td><td>texniki@paradeigma.gr</td></tr></table></body></html>"""
    got = {h.email: (h.dep.department, h.phone) for h in ce.extract(ce.html_document(html.encode(), "https://paradeigma.gr/x"))}
    assert got == {"protokollo@paradeigma.gr": ("PROTOCOL", "+302101234567"),
                   "sport@paradeigma.gr": ("SPORTS", "+302101234568"),
                   "texniki@paradeigma.gr": ("TECHNICAL_SERVICES", "+302101234569")}


@pytest.mark.parametrize("text,expected", [
    ("Κεντρικό Πρωτόκολλο", "PROTOCOL"), ("ΤΜΗΜΑ ΠΡΟΜΗΘΕΙΩΝ ΚΑΙ ΑΠΟΘΗΚΗΣ", "PROCUREMENT"),
    ("Τμήμα Αθλητισμού", "SPORTS"), ("Διεύθυνση Τεχνικών Υπηρεσιών", "TECHNICAL_SERVICES"),
    ("Αντιδήμαρχος Αθλητισμού και Νεολαίας", "DEPUTY_MAYOR_SPORTS"),
    ("Διεύθυνση Οικονομικών Υπηρεσιών", "FINANCIAL_SERVICES"), ("Γραφείο Δημάρχου", "MAYOR_OFFICE"),
    ("Δημοτικό Κολυμβητήριο", "SPORTS_FACILITIES")])
def test_department_classification(text, expected):
    assert classify({"line": text}, "x@paradeigma.gr").department == expected


def test_greek_normalisation():
    assert {municipality_key(x) for x in ("ΔΗΜΟΣ ΙΛΙΟΥ", "Δήμος Ιλίου", "ΔΗΜΟΥ ΙΛΙΟΥ", "δημος  ιλιου", "ΔΗΜΟΣ IΛIOY")} == {"ΙΛΙΟΥ"}
    assert normalize_email(" Info@Paradeigma.GR ") == "info@paradeigma.gr"
    assert normalize_phone("213-2030 185") == normalize_phone("+30 2132030185") == "+302132030185"
    assert ce.find_phones("Ημερομηνία 27/11/2026 12:00") == []


@pytest.mark.parametrize("name", ["ΔΗΜΟΤΙΚΗ ΕΠΙΧΕΙΡΗΣΗ ΥΔΡΕΥΣΗΣ ΑΠΟΧΕΤΕΥΣΗΣ ΛΑΡΙΣΑΣ", "ΔΕΥΑ ΛΑΡΙΣΑΣ"])
def test_separate_entities_are_not_municipalities(name):
    assert is_separate_entity(name) and not looks_like_municipality(name)


# ---------------------------------------------------------------- mistakes found when the pilot was reviewed

def page(html, title="Επικοινωνία"):
    return ce.html_document(f"<html><head><title>{title}</title></head><body>{html}</body></html>".encode(), "https://paradeigma.gr/x")


def kept(html, title="Επικοινωνία"):
    return {h.email or h.phone: h for h in select_hits([page(html, title)], {"paradeigma.gr"})[0]}


def test_row_with_its_own_name_does_not_inherit_the_heading():
    got = kept("""<h2>Για θέματα που αφορούν τις Οικονομικές υπηρεσίες</h2><table>
    <tr><td>Τμήμα Ταμείου</td><td>2810 111111</td><td>tam@paradeigma.gr</td></tr>
    <tr><td>Κοινωνικό Φαρμακείο</td><td>2810 222222</td><td>farmakeio@paradeigma.gr</td></tr></table>""")
    assert got["tam@paradeigma.gr"].dep.department == "FINANCIAL_SERVICES"
    assert got["farmakeio@paradeigma.gr"].dep.department == "OTHER"


def test_other_bodies_and_clubs_are_not_the_municipality():
    got = kept("""<h2>Ειρηνοδικείο</h2><table><tr><td>Πρωτόκολλο</td><td>213 2127680</td></tr></table>
    <h2>Σύλλογοι</h2><table><tr><td>Αθλητικός Σύλλογος Νίκη</td><td>210 5728623</td><td>niki@gmail.com</td></tr></table>""")
    assert got == {}


def test_a_purchase_in_a_sentence_is_not_the_procurement_department():
    got = kept("<p>Σας αποστέλλουμε την τεχνική έκθεση της προμήθειας.</p><p>Email: abc@paradeigma.gr</p>")
    assert got["abc@paradeigma.gr"].dep.department != "PROCUREMENT"
    pdf = ce.Document("https://paradeigma.gr/d.pdf", "PDF", "ΔΙΑΚΗΡΥΞΗ ΠΡΟΜΗΘΕΙΩΝ", [ce.Line("Email: abc@paradeigma.gr")])
    assert ce.extract(pdf)[0].dep.department == "UNKNOWN"


def test_nearest_unit_wins_over_the_street_address():
    got = kept("""<p>Διεύθυνση Τεχνικών Υπηρεσιών</p><p>Τμήμα Τελών Στάθμευσης</p>
    <p>Διεύθυνση: Οδός Γυμναστηρίου 19</p><p>Email: abc@paradeigma.gr</p>""")
    assert got["abc@paradeigma.gr"].dep.department == "OTHER"


@pytest.mark.parametrize("email,context,expected", [
    ("betsis@paradeigma.gr", "Αντιδήμαρχος Αθλητισμού Γεώργιος Μπέτσης", "INDIVIDUAL"),
    ("papadaki-e@paradeigma.gr", "", "INDIVIDUAL"), ("prom@paradeigma.gr", "Τμήμα Προμηθειών Γεώργιος Μπέτσης", "UNKNOWN"),
    ("protokollo@paradeigma.gr", "Μαρία Πρωτοκόλλου", "INSTITUTIONAL")])
def test_personal_addresses(email, context, expected):
    assert ce.contact_type(email, context) == expected


def test_job_title_is_only_the_office():
    role = lambda t: ce.clean_role(ce._ROLE.search(t))
    assert role("Προιστάμενος/η E-mail Τηλέφωνα") is None
    assert role("Αντιδήμαρχος Αθλητισμού · Διεύθυνση: Οδός 3") == "Αντιδήμαρχος Αθλητισμού"


def test_independent_organisation_is_not_a_department():
    got = kept("""<h2>Διοίκηση / Προμήθειες</h2><p>opaapdioik@paradeigma.gr</p>
    <h2>ΠΡΟΕΔΡΟΣ Ο.Π.Α.Α.Π.</h2><p>Πρωτόκολλο 210 5701091 grammateia@paradeigma.gr</p>""")
    assert all(h.separate_entity for h in got.values()) and len(got) == 2


def test_staff_grade_directory_rows_and_long_sentences_name_no_department():
    got = kept("""<p>3. KEΠ 0207 Προϊστάμενος: Τσίντζης Βασίλειος, ΠΕ Διοικητικού-Οικονομικού koilada@paradeigma.gr</p>
    <p>Βησσαρίων ΜΠΟΝΙΑΣ Πρωτόκολλο 2414.400.715</p><p>ΙΑΤΡΕΙΟ 3ος Όροφος iatr@paradeigma.gr</p>""")
    assert got["koilada@paradeigma.gr"].dep.department not in ("FINANCIAL_SERVICES", "ADMINISTRATION")
    assert got["iatr@paradeigma.gr"].dep.department != "PROTOCOL"
    assert kept("""<p>Η ηλεκτρονική υπηρεσία αφορά στην ενημέρωση των πολιτών με γεωχωρική πληροφορία για την
    εξέλιξη των δημοσίων συμβάσεων.</p><p>Τηλ. 2613 602200</p>""") == {}


@pytest.mark.parametrize("email,context,person", [
    ("s.lefa@paradeigma.gr", "Αρμόδια: Σ.Λέφα", None), ("skotrotsiou@paradeigma.gr", "", "Κοτρώτσιου Στεργιανή"),
    ("etsaka@paradeigma.gr", "Τσάκα-Αποστολοπούλου Ειρήνη", None), ("tavernarakis@paradeigma.gr", "", None)])
def test_more_personal_addresses(email, context, person):
    assert ce.contact_type(email, context, person) == "INDIVIDUAL"
