"""Fixtures: a tiny municipalities database with the real schema's columns (fake institutional data only)."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services"))

SCHEMA = """
create table municipalities(id integer primary key, official_code text, name_el text, name_en text, normalized_name text,
  afm text, diavgeia_uid text, kimdis_key text, region text, regional_unit text, postal_address text, postal_code text,
  website text, general_email text, general_phone text, active integer, discovery_status text, last_checked_at text,
  created_at text, updated_at text);
create table departments(id integer primary key, municipality_id integer, department_type text, department_name_el text);
create table contacts(id integer primary key, municipality_id integer, department_id integer, contact_name text,
  job_title text, email text, normalized_email text, phone text, normalized_phone text, contact_type text,
  verification_status text, confidence_score integer, manually_verified integer, do_not_contact integer, active integer,
  first_seen_at text, last_seen_at text);
create table contact_departments(contact_id integer, department_id integer, evidence_level text, evidence_text text);
create table contact_sources(contact_id integer, source_url text, source_type text, source_title text, evidence_text text,
  extracted_at text, source_publication_date text);
create table discovery_runs(id integer primary key, municipality_id integer, started_at text, completed_at text, status text,
  pages_scanned integer, contacts_found integer, contacts_updated integer, errors integer, error_details text);
create table municipality_procurement_links(id integer primary key, municipality_id integer, source text);
create table registry_sources(id integer primary key, municipality_id integer, field text, value text, source text,
  source_url text, retrieved_at text);
create table suppressions(id integer primary key, normalized_email text, reason text, created_at text);
"""

DEPTS = {1: "PROCUREMENT", 2: "PROTOCOL", 3: "SPORTS", 4: "OTHER", 5: "SPORTS_FACILITIES", 6: "DEPUTY_MAYOR_SPORTS"}
# id, dept, name, title, email, phone, type, status, conf, evidence_level, evidence
CONTACTS = [
    (1, 1, None, None, "promithies@demo-dimos.gr", "2100000001", "INSTITUTIONAL", "OFFICIAL_SOURCE_CONFIRMED", 90, "line", "Τμήμα Προμηθειών"),
    (2, 1, "Α. Υπάλληλος", None, "a.ypallilos@demo-dimos.gr", "2100000002", "INDIVIDUAL", "NEEDS_REVIEW", 80, "near", "Τμήμα Προμηθειών, πληροφορίες"),
    (3, 2, None, None, "protokollo@demo-dimos.gr", "2100000003", "INSTITUTIONAL", "OFFICIAL_SOURCE_CONFIRMED", 95, "line", "Πρωτόκολλο"),
    (4, 3, None, None, "omilos@gmail.com", "2100000004", "UNKNOWN", "NEEDS_REVIEW", 60, "near", "ΑΘΛΗΤΙΚΟΣ ΣΥΛΛΟΓΟΣ ΔΕΜΟ"),
    (5, 1, None, None, "info@supplier-demo.com", "2100000005", "UNKNOWN", "NEEDS_REVIEW", 50, "near", "ΠΡΟΣ τον οικονομικό φορέα"),
    (6, 4, None, None, "kep@demo-dimos.gr", "2100000001", "INSTITUTIONAL", "OFFICIAL_SOURCE_CONFIRMED", 90, "line", "ΚΕΠ"),
    (7, 6, None, "Αντιδήμαρχος Πολιτικής Προστασίας", "civil@demo-dimos.gr", "2100000007", "UNKNOWN", "OFFICIAL_SOURCE_CONFIRMED", 90, "line", "Αντιδήμαρχος Πολιτικής Προστασίας"),
    (8, 5, None, None, None, "2100000008", "UNKNOWN", "OFFICIAL_SOURCE_CONFIRMED", 70, "line", "Κλειστό Γυμναστήριο Δέμο"),
]


@pytest.fixture()
def base_db(tmp_path) -> Path:
    p = tmp_path / "municipalities.sqlite"
    db = sqlite3.connect(p)
    db.executescript(SCHEMA)
    db.execute("""insert into municipalities(id, official_code, name_el, afm, kimdis_key, region, regional_unit, website,
                  general_email, general_phone, active, discovery_status) values
                  (1, '9901', 'ΔΗΜΟΣ ΔΕΜΟ', '000000001', '1', 'ΔΟΚΙΜΗΣ', 'ΔΟΚΙΜΗΣ', 'https://www.demo-dimos.gr',
                   'info@demo-dimos.gr', '2100000000', 1, 'COMPLETED'),
                  (2, '9902', 'ΔΗΜΟΣ ΑΛΛΟΣ', '000000002', '2', 'ΔΟΚΙΜΗΣ', 'ΔΟΚΙΜΗΣ', 'https://www.allos.gr',
                   'info@allos.gr', '2100000100', 1, 'NOT_STARTED')""")
    for i, t in DEPTS.items():
        db.execute("insert into departments values (?,?,?,?)", (i, 1, t, t))
    for cid, dep, name, title, email, phone, ctype, st, conf, lvl, ev in CONTACTS:
        db.execute("insert into contacts values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (cid, 1, dep, name, title, email, email, phone, "+30" + phone, ctype, st, conf, 0, 0, 1,
                    "2026-12-01", "2026-12-30"))
        db.execute("insert into contact_departments values (?,?,?,?)", (cid, dep, lvl, ev))
        db.execute("insert into contact_sources values (?,?,?,?,?,?,?)",
                   (cid, "https://www.demo-dimos.gr/contact", "HTML", "Επικοινωνία", ev, "2026-12-30", None))
    db.execute("insert into discovery_runs(municipality_id, started_at, completed_at, status) values (1, '2026-12-30', '2026-12-30', 'COMPLETED')")
    db.commit()
    db.close()
    return p


@pytest.fixture()
def overlay(tmp_path):
    from overlay import Overlay
    return Overlay(tmp_path / "overlay" / "contact_intel.sqlite")
