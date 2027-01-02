"""Phase 2 tests: contact intelligence, overlay protection/history/backup, private service security, Ilion regression."""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

import contact_model
import intel
import overlay as overlay_mod
import radar_service

REPO = Path(__file__).resolve().parents[2]


def model(base_db, ov):
    return contact_model.build(intel.load_base(base_db), ov)


def by_email(m, email):
    return next(c for c in m["contacts"] if c.get("email") == email)


# ------------------------------------------------------------------ intelligence

def test_roles_tiers_and_two_separate_scores(base_db, overlay):
    m = model(base_db, overlay)
    proc = by_email(m, "promithies@demo-dimos.gr")
    assert proc["intel"]["role"] == "PROCUREMENT" and proc["intel"]["tier"] == 1
    assert proc["intel"]["institutional"] and proc["intel"]["explicit"]
    other = by_email(m, "kep@demo-dimos.gr")
    assert other["intel"]["tier"] == 3 and other["intel"]["relevance"] < 20
    # confidence measures the data, relevance the business value: an OTHER contact can be very reliable
    assert other["intel"]["confidence"] >= 90 > other["intel"]["relevance"]


def test_supplier_and_club_are_not_recommended(base_db, overlay):
    m = model(base_db, overlay)
    sup = by_email(m, "info@supplier-demo.com")
    club = by_email(m, "omilos@gmail.com")
    assert sup["intel"]["supplier_suspect"] and sup["intel"]["relevance"] == 0 and not sup["eligible"]
    assert club["intel"]["third_party"] and not club["eligible"]
    rec = next(x for x in m["municipalities"] if x["official_code"] == "9901")["recommendations"]
    picked = {r["primary"] for r in rec.values()} | {k for r in rec.values() for k in r["alternatives"]}
    assert sup["key"] not in picked and club["key"] not in picked


def test_deputy_mayor_of_other_portfolio_is_flagged(base_db, overlay):
    c = by_email(model(base_db, overlay), "civil@demo-dimos.gr")
    assert c["intel"]["role_mismatch"] and c["intel"]["relevance"] < 70
    assert not c["eligible"]  # another portfolio's deputy mayor is never recommended, even as the only candidate


def test_central_mailbox_beats_sub_desk_and_portfolio_names():
    # Peristeri / Piraeus: dpa@, poleodomia@ are directorate desks listed under protocol; protokollo@ is the central one.
    def c(email, conf):
        return {"email": email, "intel": {"institutional": True, "role_mismatch": None, "explicit": True,
                                          "evidence_level": "line", "latest_source": None, "confidence": conf}}
    desk, central = c("dpa@peristeri.gr", 95), c("protokollo@peristeri.gr", 86)
    assert sorted([desk, central], key=lambda x: intel.rank_key(x, "PROTOCOL"))[0] is central
    assert intel.role_mailbox(c("athlitiko@x.gr", 1), "SPORTS_FACILITIES")
    assert intel.OTHER_PORTFOLIO.search("antenvironment.patras") and intel.OTHER_PORTFOLIO.search("poleodomia")
    assert not intel.OTHER_PORTFOLIO.search("sportdirectorate")


def test_recommendation_prefers_institutional_and_dedups(base_db, overlay):
    m = model(base_db, overlay)
    mu = next(x for x in m["municipalities"] if x["official_code"] == "9901")
    proc = mu["recommendations"]["PROCUREMENT"]
    assert proc["primary"] == "e:promithies@demo-dimos.gr"
    assert "e:a.ypallilos@demo-dimos.gr" in proc["alternatives"]
    assert len(set([proc["primary"], *proc["alternatives"]])) == 1 + len(proc["alternatives"])
    assert "PROCUREMENT" in mu["covered_roles"] and "SPORTS" in mu["missing_roles"]


def test_preferred_override_wins(base_db, overlay):
    overlay.set_preferred("9901", "PROCUREMENT", "e:a.ypallilos@demo-dimos.gr")
    rec = next(x for x in model(base_db, overlay)["municipalities"] if x["official_code"] == "9901")["recommendations"]
    assert rec["PROCUREMENT"]["primary"] == "e:a.ypallilos@demo-dimos.gr"
    assert rec["PROCUREMENT"]["preferred"] == "e:a.ypallilos@demo-dimos.gr"


def test_recommended_is_never_approved_for_outreach(base_db, overlay):
    m = model(base_db, overlay)
    assert m["coverage"]["recommended"] > 0
    assert not any(c["approved_outreach"] for c in m["contacts"])


def test_coverage_separates_registry_from_pilot(base_db, overlay):
    cov = model(base_db, overlay)["coverage"]
    assert cov["registered"] == 2 and cov["searched"] == 1
    assert cov["roles"]["PROCUREMENT"] == 1 and cov["roles"]["SPORTS"] == 0


# ------------------------------------------------------------------ overlay: manual protection, history, backup

def test_corrected_fields_survive_rediscovery(base_db, overlay):
    overlay.contact_action("9901", "e:protokollo@demo-dimos.gr", "correct", {"fields": {"contact_name": "Κεντρικό Πρωτόκολλο"}})
    # discovery rewrites the base row (as an automatic refresh would)
    db = sqlite3.connect(base_db)
    db.execute("update contacts set contact_name='ΑΛΛΟ', confidence_score=40 where id=3")
    db.commit(); db.close()
    c = by_email(model(base_db, overlay), "protokollo@demo-dimos.gr")
    assert c["contact_name"] == "Κεντρικό Πρωτόκολλο" and c["original"]["contact_name"] == "ΑΛΛΟ"
    assert c["intel"]["confidence"] == 100 and c["review_state"] == "CORRECTED"


def test_confirmed_contact_survives_missing_base_row(base_db, overlay):
    overlay.contact_action("9901", "e:promithies@demo-dimos.gr", "confirm")
    db = sqlite3.connect(base_db)
    db.execute("delete from contact_departments where contact_id=1"); db.execute("delete from contact_sources where contact_id=1")
    db.execute("delete from contacts where id=1")
    db.commit(); db.close()
    c = by_email(model(base_db, overlay), "promithies@demo-dimos.gr")
    assert c["missing_from_source"] and c["review_state"] == "CONFIRMED"


def test_inactive_unreviewed_contacts_are_hidden(base_db, overlay):
    db = sqlite3.connect(base_db)
    db.execute("update contacts set active=0 where id=6")
    db.commit(); db.close()
    m = model(base_db, overlay)
    assert not any(c.get("email") == "kep@demo-dimos.gr" for c in m["contacts"]) and m["inactive_contacts"] == 1


def test_history_and_rules(overlay):
    overlay.contact_action("9901", "e:x@demo-dimos.gr", "reject")
    with pytest.raises(ValueError):
        overlay.contact_action("9901", "e:x@demo-dimos.gr", "approve")       # rejected cannot be approved
    overlay.contact_action("9901", "e:y@demo-dimos.gr", "dnc")
    with pytest.raises(ValueError):
        overlay.contact_action("9901", "e:y@demo-dimos.gr", "approve")       # do-not-contact cannot be approved
    with pytest.raises(ValueError):
        overlay.contact_action("9901", "e:y@demo-dimos.gr", "explode")
    h = overlay.history("9901")
    assert [x["action"] for x in h][:2] == ["dnc", "reject"] and h[1]["after"]["status"] == "REJECTED"
    assert all(x["at"] for x in h)


def test_manual_contact_validation(overlay):
    with pytest.raises(ValueError):
        overlay.add_contact("9901", {"contact_name": "Χωρίς στοιχεία"})
    with pytest.raises(ValueError):
        overlay.add_contact("9901", {"email": "not-an-email"})
    k = overlay.add_contact("9901", {"email": "Athlitismos@Demo-Dimos.gr", "role": "SPORTS"})
    assert k.startswith("m:") and overlay.manual()[0]["email"] == "athlitismos@demo-dimos.gr"


def test_backup_before_schema_migration(tmp_path, monkeypatch):
    p = tmp_path / "ov.sqlite"
    ov = overlay_mod.Overlay(p)
    ov.add_note("9901", "πριν τη μετάβαση")
    ov.db.close()
    monkeypatch.setitem(overlay_mod.MIGRATIONS, 2, "create table extra(x integer);")
    ov2 = overlay_mod.Overlay(p)
    backups = list((tmp_path / "backups").glob("ov-before-v2-*.sqlite"))
    assert len(backups) == 1 and ov2.version() == 2
    b = sqlite3.connect(backups[0])
    assert b.execute("select body from municipality_notes").fetchone()[0] == "πριν τη μετάβαση"
    b.close()


# ------------------------------------------------------------------ private service

@pytest.fixture()
def service(base_db, overlay):
    radar = radar_service.Radar(overlay, base_db)
    srv = radar_service.serve(0, radar, token="t" * 40)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{srv.server_port}", "t" * 40
    srv.shutdown()


def call(url, path, token=None, body=None, headers=None):
    h = {"Content-Type": "application/json", **(headers or {})}
    if token:
        h["X-Radar-Token"] = token
    req = urllib.request.Request(url + path, data=json.dumps(body).encode() if body is not None else None, headers=h,
                                 method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_service_requires_token_and_local_origin(service):
    url, token = service
    assert call(url, "/api/health")[0] == 401
    assert call(url, "/api/health", "wrong-token")[0] == 401
    assert call(url, "/api/health", token, headers={"Origin": "https://evil.example"})[0] == 403
    assert call(url, "/api/health", token, headers={"Host": "evil.example:5176"})[0] == 403
    assert call(url, "/api/health", token, headers={"Origin": "http://127.0.0.1:5174"})[0] == 200
    assert call(url, "/api/../etc/passwd", token)[0] == 404
    assert call(url, "/api/exec", token, body={"cmd": "dir"})[0] == 404


def test_service_validates_and_edits(service):
    url, token = service
    st, _ = call(url, "/api/contacts/action", token, {"code": "9901", "key": "e:promithies@demo-dimos.gr", "action": "drop table"})
    assert st == 400
    st, _ = call(url, "/api/contacts/action", token, {"code": "x'--", "key": "e:promithies@demo-dimos.gr", "action": "confirm"})
    assert st == 400
    st, _ = call(url, "/api/contacts/action", token, {"code": "9901", "key": "e:promithies@demo-dimos.gr", "action": "confirm"})
    assert st == 200
    st, raw = call(url, "/api/data", token)
    data = json.loads(raw)
    c = next(c for c in data["contacts"] if c["key"] == "e:promithies@demo-dimos.gr")
    assert c["review_state"] == "CONFIRMED" and not c["approved_outreach"]
    st, _ = call(url, "/api/contacts", token, {"code": "9901", "email": "new@demo-dimos.gr", "source_url": "javascript:alert(1)"})
    assert st == 400
    st, raw = call(url, "/api/history?code=9901", token)
    assert json.loads(raw)["history"][0]["action"] == "confirm"


def test_refresh_is_limited_to_pilot(service):
    url, token = service
    st, raw = call(url, "/api/refresh", token, {"code": "9902"})
    assert st == 409 and "πιλοτικό" in json.loads(raw)["error"]


def test_service_export_workbook(service):
    url, token = service
    st, raw = call(url, "/api/export", token, {"codes": ["9901"]})
    assert st == 200 and raw[:2] == b"PK"
    from openpyxl import load_workbook
    from io import BytesIO
    wb = load_workbook(BytesIO(raw))
    assert "LEDIT Recommended Contacts" in wb.sheetnames
    emails = [r[4] for r in wb["LEDIT Recommended Contacts"].iter_rows(min_row=2, values_only=True)]
    assert "promithies@demo-dimos.gr" in emails and "info@supplier-demo.com" not in emails and "kep@demo-dimos.gr" not in emails


# ------------------------------------------------------------------ official procurement document (Ilion regression)

ILION_PDF = Path(os.environ.get("APPDATA", "")) / "LEDitRadar" / "municipalities" / "cache" / "kimdis" / "26PROC020460588.pdf"
VENV = Path(os.environ.get("LOCALAPPDATA", "")) / "LEDitRadar" / "venv-municipalities" / "Scripts" / "python.exe"


@pytest.mark.skipif(not (ILION_PDF.exists() and VENV.exists()), reason="ΚΗΜΔΗΣ PDF or module environment not available")
def test_ilion_26PROC020460588_authority_vs_supplier():
    p = subprocess.run([str(VENV), str(REPO / "radar_v2" / "services" / "procurement_contacts.py"), "4705", "--pdf", str(ILION_PDF)],
                       cwd=REPO, capture_output=True, encoding="utf-8", timeout=120)
    assert p.returncode == 0, p.stderr
    res = json.loads(p.stdout)
    kept = {(h["email"], h["department_type"]) for h in res["kept"]}
    assert ("kentrikigrammateia@ilion.gr", "PROTOCOL") in kept
    assert ("promithies@ilion.gr", "PROCUREMENT") in kept
    assert any(h["email"] == "promithies@ilion.gr" and h["phone"] == "+302132030185" for h in res["kept"])
    assert "info@quinceelectronics.com" not in {h["email"] for h in res["kept"]}
    assert any(r["email"] == "info@quinceelectronics.com" and "προμηθευτής" in r["reason"] for r in res["rejected"])
