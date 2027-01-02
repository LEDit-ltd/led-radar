"""Integrity, repeatable imports, manual work, resume and export."""
import dataclasses
import json

import pytest
from conftest import add_municipality
from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from municipalities import contact_extractor as ce
from municipalities import discovery, exporter, procurement_matcher as pm, registry
from municipalities.config import REPO, Config
from municipalities.deduplication import upsert
from municipalities.department_classifier import Classification
from municipalities.models import Contact, DiscoveryRun, Municipality, ProcurementLink, RegistrySource


def hit(email, department="PROCUREMENT", phone=None, level="line", url="https://paradeigma.gr/a"):
    return ce.Hit(email, phone, phone, Classification(department, level, "Τμήμα"), url, "HTML", "t", "e",
                  contact_type="INSTITUTIONAL")


def entry(code="4705", name="ΙΛΙΟΥ", **values):
    e = registry.Entry(name, "ΔΥΤΙΚΟΥ ΤΟΜΕΑ ΑΘΗΝΩΝ")
    for f, v in dict(official_code=code, name_el=f"ΔΗΜΟΣ {name}", region="ΑΤΤΙΚΗΣ", regional_unit=e.unit, **values).items():
        e.put(f, "KEDE" if f == "website" else "ELSTAT", v, "https://example.org")
    e.aliases.add((name, "ELSTAT"))
    return e


# ---------------------------------------------------------------- registry

def test_import_is_repeatable(make):
    with make() as s:
        assert registry.store(s, [entry(), entry("4701", "ΑΙΓΑΛΕΩ")]) == (2, 0)
        s.commit()
        assert registry.store(s, [entry(), entry("4701", "ΑΙΓΑΛΕΩ")]) == (0, 0)
        s.commit()
        assert registry.store(s, [entry(website="https://new.gr"), entry("4701", "ΑΙΓΑΛΕΩ")]) == (0, 1)
        s.commit()
        assert s.scalar(select(func.count()).select_from(Municipality)) == 2


def test_manual_registry_value_survives_import(make):
    with make() as s:
        registry.store(s, [entry(website="https://old.gr")])
        m = s.scalar(select(Municipality))
        m.website = "https://by-hand.gr"
        m.registry_sources.append(RegistrySource(field="website", source="MANUAL", value=m.website, source_url=""))
        s.commit()
        registry.store(s, [entry(website="https://old.gr")])
        assert m.website == "https://by-hand.gr"


@pytest.mark.parametrize("field,value", [("official_code", "4705"), ("afm", "090076918"), ("diavgeia_uid", "1")])
def test_no_duplicate_municipalities(make, field, value):
    with make() as s:
        add_municipality(s, "ΔΗΜΟΣ ΙΛΙΟΥ", "4705", "090076918", uid="1")
        other = dict(official_code="4799", afm="094014201", diavgeia_uid="2") | {field: value}
        s.add(Municipality(name_el="ΔΗΜΟΣ ΑΛΛΟΣ", normalized_name="ΑΛΛΟΣ", regional_unit="X", **other))
        with pytest.raises(IntegrityError):
            s.commit()


def test_afm_check_digit():
    assert registry.valid_afm("090076918") and not registry.valid_afm("090076919")


# ---------------------------------------------------------------- contacts

def test_no_duplicate_contacts_and_repeatable(make):
    with make() as s:
        m = add_municipality(s, "ΔΗΜΟΣ ΙΛΙΟΥ", "4705")
        hits = [hit("a@paradeigma.gr", phone="+302101234567"), hit("a@paradeigma.gr", "PROTOCOL", url="https://paradeigma.gr/b"),
                hit(None, "SPORTS", "+302101234568")]
        assert upsert(s, m, hits)[:2] == (2, 0)
        s.commit()
        assert upsert(s, m, hits)[:2] == (0, 0)
        s.commit()
        c = s.scalar(select(Contact).where(Contact.normalized_email == "a@paradeigma.gr"))
        assert len(c.sources) == 2 and set(exporter.deps(c)) == {"PROCUREMENT", "PROTOCOL"}
        s.add(Contact(municipality_id=m.id, email="A@paradeigma.gr", normalized_email="a@paradeigma.gr"))
        with pytest.raises(IntegrityError):
            s.commit()


def test_manual_verification_is_preserved(make):
    from municipalities.email_validator import validate
    with make() as s:
        m = add_municipality(s, "ΔΗΜΟΣ ΙΛΙΟΥ", "4705")
        upsert(s, m, [hit("a@paradeigma.gr")])
        c = s.scalar(select(Contact))
        c.manually_verified, c.verification_status, c.confidence_score = True, "MANUALLY_VERIFIED", 100
        c.job_title, c.phone, c.normalized_phone = "Χειροκίνητα", "210 0000000", "+302100000000"
        s.commit()
        upsert(s, m, [dataclasses.replace(hit("a@paradeigma.gr", "SPORTS", "+302101234567"), job_title="Άλλο")])
        validate(c, {"paradeigma.gr"}, lambda d: False, set())
        s.commit()
        assert (c.job_title, c.normalized_phone, exporter.deps(c)) == ("Χειροκίνητα", "+302100000000", ["PROCUREMENT"])
        assert (c.verification_status, c.confidence_score) == ("MANUALLY_VERIFIED", 100)


def test_new_search_hides_what_it_no_longer_finds_but_not_manual_work(make):
    with make() as s:
        m = add_municipality(s, "ΔΗΜΟΣ ΙΛΙΟΥ", "4705")
        upsert(s, m, [hit("old@paradeigma.gr"), hit("kept@paradeigma.gr"), hit("hand@paradeigma.gr")])
        s.commit()
        by = {c.email: c for c in m.contacts}
        by["hand@paradeigma.gr"].manually_verified = True
        discovery.retire_unseen(m, upsert(s, m, [hit("kept@paradeigma.gr", "SPORTS")])[2])
        s.commit()
        assert {e: c.active for e, c in by.items()} == {"old@paradeigma.gr": False, "kept@paradeigma.gr": True,
                                                        "hand@paradeigma.gr": True}
        assert exporter.deps(by["kept@paradeigma.gr"]) == ["SPORTS"]  # the latest search decides


# ---------------------------------------------------------------- interruption

def test_resume_after_interruption(cfg, make, monkeypatch):
    with make() as s:
        ids = [add_municipality(s, f"ΔΗΜΟΣ {n}", str(i), site=f"https://m{i}.gr").id for i, n in enumerate("ΑΒΓΔ", 1)]
    calls = []

    def fake(cfg, make, fetcher, mx, mid, progress=None, kimdis=None):
        calls.append(mid)
        if len(calls) == 2:
            fetcher.stop.set()
        with make() as s:
            s.get(Municipality, mid).discovery_status = "COMPLETED"
            s.commit()
        return {"name": str(mid), "status": "COMPLETED"}

    monkeypatch.setattr(discovery, "discover_one", fake)
    cfg.concurrency = 1
    discovery.run_all(cfg, make, ids, lambda *a: None)
    with make() as s:
        left = discovery.pending(s)
        s.add(DiscoveryRun(municipality_id=left[0]))  # as a crash would leave it
        s.commit()
    assert sorted(calls + left) == ids and left
    discovery.run_all(cfg, make, left, lambda *a: None)
    with make() as s:
        assert discovery.pending(s) == []
        assert s.scalar(select(DiscoveryRun.status)) == "INTERRUPTED"
    assert sorted(calls) == ids  # nobody twice


# ---------------------------------------------------------------- procurement

SUPPLIER_AFM = "800505932"


def test_supplier_afm_never_identifies_the_authority(make, tmp_path):
    (tmp_path / "tenders.json").write_text('{"tenders": []}', encoding="utf-8")
    award = {"ada": "Χ1", "org": "ΥΠΟΥΡΓΕΙΟ", "afm": SUPPLIER_AFM, "company": "ΔΗΜΟΣ ΙΛΙΟΥ ΑΕ", "subject": "Οθόνη", "type": "Ανάθεση"}
    (tmp_path / "competitors.json").write_text(json.dumps({"awards": [award]}), encoding="utf-8")
    with make() as s:
        add_municipality(s, "ΔΗΜΟΣ ΙΛΙΟΥ", "4705", SUPPLIER_AFM)  # worst case: the same number
        notices = pm.load_notices(tmp_path)
        assert notices[0].authority_afm is None
        assert pm.match_all(s, notices)["links"] == 0


def record(kind, ref, **more):
    return pm.kimdis_notice(kind, {
        "referenceNumber": ref, "title": "Προμήθεια ηλεκτρονικού πίνακα αποτελεσμάτων", "submissionDate": "2026-12-16T10:00:00",
        "organizationVatNumber": "090076918", "organization": {"key": "1", "value": "ΔΗΜΟΣ ΜΕ ΑΛΛΟ ΟΝΟΜΑ"},
        "totalCostWithoutVAT": 100.0, **more})


def test_stages_of_one_purchase_are_counted_once(make):
    supplier = {"contractingMembersDataList": [{"vatNumber": SUPPLIER_AFM, "name": "ΠΡΟΜΗΘΕΥΤΗΣ ΕΕ"}]}
    chain = [record("request", "26REQ1"), record("notice", "26PROC1", noticeType={"value": "Πρόσκληση"}, approvedRequests=[{"code": "26REQ1"}]),
             record("auction", "26AWRD1", approvedRequestsList=[{"code": "26REQ1"}], ada="ΑΔΑ1", contractingDataDetails=supplier),
             record("contract", "26SYMV1", title="Σύμβαση", auctionRefNo=["26AWRD1"], noticeRefNo=[]),
             record("notice", "26PROC9", title="Άλλη ανεξάρτητη προμήθεια οθονών LED", noticeType={"value": "Διακήρυξη"})]
    diavgeia = pm.Notice("ΔΙΑΥΓΕΙΑ:ΑΔΑ1", "ΔΙΑΥΓΕΙΑ", "ΑΔΑ1", "ΔΗΜΟΣ ΙΛΙΟΥ", stage="AWARD", title="Ανάθεση")
    with make() as s:
        m = add_municipality(s, "ΔΗΜΟΣ ΙΛΙΟΥ", "4705", "090076918")
        for _ in range(2):  # repeating it changes nothing
            r = pm.match_all(s, chain + [diavgeia])
            assert (r["links"], r["procurements"]) == (6, 2)
            assert r["stages"] == {"BUDGET_APPROVAL": 1, "INVITATION": 1, "TENDER_NOTICE": 1, "AWARD": 2, "CONTRACT": 1}
        links = {l.external_reference: l for l in s.scalars(select(ProcurementLink))}
        assert links["26PROC1"].match_method == "AFM" and links["26PROC1"].municipality_id == m.id


def test_rejected_match_stays_rejected(make):
    with make() as s:
        add_municipality(s, "ΔΗΜΟΣ ΙΛΙΟΥ", "4705", "090076918")
        pm.match_all(s, [record("notice", "26PROC1")])
        s.scalar(select(ProcurementLink)).review_status = "REJECTED"
        s.commit()
        assert pm.match_all(s, [record("notice", "26PROC1")])["links"] == 0


def test_same_name_in_two_regions_goes_to_review(make):
    with make() as s:
        add_municipality(s, "ΔΗΜΟΣ ΗΡΑΚΛΕΙΟΥ", "1", unit="ΒΟΡΕΙΟΥ ΤΟΜΕΑ ΑΘΗΝΩΝ")
        crete = add_municipality(s, "ΔΗΜΟΣ ΗΡΑΚΛΕΙΟΥ", "2", region="ΚΡΗΤΗΣ", unit="ΗΡΑΚΛΕΙΟΥ")
        matcher = pm.Matcher(s)
        assert {x[3] for x in matcher.match(pm.Notice("k", "TED", "r", "ΔΗΜΟΣ ΗΡΑΚΛΕΙΟΥ"))} == {"NEEDS_REVIEW"}
        assert [x[0].id for x in matcher.match(pm.Notice("k", "TED", "r", "ΔΗΜΟΣ ΗΡΑΚΛΕΙΟΥ ΚΡΗΤΗΣ"))] == [crete.id]


# ---------------------------------------------------------------- export, privacy

SHEETS = ["Dashboard", "Municipalities", "All Contacts", "Protocol", "Procurement", "Sports", "Technical Services",
          "Deputy Mayors", "Missing Information", "Procurement History", "Needs Review", "Sources", "Errors"]


def test_export(cfg, make):
    from municipalities.email_validator import validate
    with make() as s:
        done = add_municipality(s, "ΔΗΜΟΣ ΙΛΙΟΥ", "4705", site="https://www.paradeigma.gr")
        failed = add_municipality(s, "ΔΗΜΟΣ ΑΙΓΑΛΕΩ", "4701")
        add_municipality(s, "ΔΗΜΟΣ ΧΑΪΔΑΡΙΟΥ", "4706")
        done.discovery_status, failed.discovery_status = "COMPLETED", "FAILED"
        done.last_checked_at = failed.last_checked_at = exporter.datetime.now()
        for c in upsert(s, done, [dataclasses.replace(hit("a@paradeigma.gr"), job_title="=cmd()")])[2]:
            validate(c, {"paradeigma.gr"}, lambda d: True, set())
        s.commit()
        wb = load_workbook(exporter.export(cfg, s))
    assert wb.sheetnames == SHEETS
    ws = wb["Municipalities"]
    head = [c.value for c in ws[1]]
    rows = {r[0]: dict(zip(head, r)) for r in ws.iter_rows(min_row=2, values_only=True)}
    assert len(rows) == 3 and ws.freeze_panes == "B2" and ws.auto_filter.ref
    states = {n: (r["Κατάσταση αναζήτησης"], r["Κατάσταση: Προμήθειες"], r["Κατάσταση: Αθλητισμός"]) for n, r in rows.items()}
    assert states["ΔΗΜΟΣ ΙΛΙΟΥ"] == (exporter.SEARCHED, exporter.FOUND, exporter.LACKS)
    assert states["ΔΗΜΟΣ ΑΙΓΑΛΕΩ"] == (exporter.SEARCH_FAILED,) * 3
    assert states["ΔΗΜΟΣ ΧΑΪΔΑΡΙΟΥ"] == (exporter.UNCHECKED,) * 3
    cells = [c for r in wb["All Contacts"].iter_rows(min_row=2) for c in r]
    assert not any(c.data_type == "f" for c in cells) and any(c.hyperlink for c in cells)


def test_data_may_not_live_in_the_public_repository():
    with pytest.raises(ValueError):
        Config(data_dir=REPO / "docs")
