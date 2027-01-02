"""Builds the merged municipality/contact model: base database (read-only) + overlay (wins) + intelligence."""
from __future__ import annotations

import os
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import intel
from overlay import Overlay

PRIORITY_ROLES = intel.PRIMARY


def municipalities_db() -> Path:
    env = os.environ.get("LEDIT_MUNICIPALITIES_DB")
    if env:
        return Path(env)
    return Path(os.environ.get("APPDATA", Path.home())) / "LEDitRadar" / "municipalities" / "municipalities.sqlite"


def _apply_fields(c: dict, o: dict | None) -> dict:
    """Return the contact as the user should see it: corrected fields win, the original stays in 'original'."""
    if not o or not o.get("fields"):
        return c
    c = dict(c)
    c["original"] = {k: c.get(k) for k in o["fields"]}
    for k, v in o["fields"].items():
        if k == "department_label":
            c["department_name_el"] = v
        else:
            c[k] = v
    if "email" in o["fields"]:
        c["normalized_email"] = intel.norm_email(c.get("email"))
    if "phone" in o["fields"]:
        c["normalized_phone"] = intel.norm_phone(c.get("phone"))
    return c


def build(base: dict, ov: Overlay, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    munis = base["municipalities"]
    by_id = {m["id"]: m for m in munis}
    overrides = ov.overrides()
    preferred = ov.preferred()
    states = ov.states()
    notes = ov.notes()
    cands = ov.candidates()
    runs = ov.runs()
    hosts = {m["id"]: intel.official_hosts(m, munis) for m in munis}

    contacts: list[dict] = []
    code_of = {m["id"]: m["official_code"] for m in munis}
    pinned = {k for k, o in overrides.items() if o["status"] in ("CONFIRMED", "CORRECTED") or o.get("approved_outreach")}
    pinned |= {(code, k) for code, roles in preferred.items() for k in roles.values()}
    seen_keys = set()
    for c in base["contacts"]:
        k = (code_of[c["municipality_id"]], intel.contact_key(c))
        if c.get("active") == 0 and k not in pinned:
            continue   # no longer found by discovery; kept in the base database, hidden here
        c = dict(c)
        c["origin"] = "DISCOVERY"
        c["missing_from_source"] = c.get("active") == 0
        seen_keys.add(k)
        contacts.append(c)
    # a user decision survives even when the base row has disappeared completely
    for (code, ckey), o in overrides.items():
        if (code, ckey) in seen_keys or ckey.startswith("m:") or (code, ckey) not in pinned or code not in {m["official_code"] for m in munis}:
            continue
        f = o.get("fields") or {}
        email = f.get("email") or (ckey[2:] if ckey.startswith("e:") else None)
        phone = f.get("phone") or (ckey[2:] if ckey.startswith("p:") else None)
        contacts.append({"id": None, "municipality_id": next(m["id"] for m in munis if m["official_code"] == code),
                         "department_id": None, "contact_name": f.get("contact_name"), "job_title": f.get("job_title"),
                         "email": email, "normalized_email": intel.norm_email(email), "phone": phone,
                         "normalized_phone": intel.norm_phone(phone), "contact_type": "UNKNOWN",
                         "verification_status": "MANUALLY_VERIFIED", "confidence_score": 100, "manually_verified": 0,
                         "do_not_contact": 0, "active": 0, "first_seen_at": None, "last_seen_at": None,
                         "department_type": None, "department_name_el": f.get("department_label"), "links": [], "sources": [],
                         "origin": "OVERLAY", "missing_from_source": True, "_ckey": ckey})
    # manual contacts, attached by official code (they survive a base rebuild)
    code_to_id = {m["official_code"]: m["id"] for m in munis}
    for mc in ov.manual():
        mid = code_to_id.get(mc["official_code"])
        if mid is None:
            continue
        contacts.append({"id": None, "municipality_id": mid, "department_id": None, "contact_name": mc["contact_name"],
                         "job_title": mc["job_title"], "email": mc["email"], "normalized_email": mc["email"],
                         "phone": mc["phone"], "normalized_phone": intel.norm_phone(mc["phone"]),
                         "contact_type": "INSTITUTIONAL", "verification_status": "MANUALLY_VERIFIED",
                         "confidence_score": 100, "manually_verified": 1, "do_not_contact": 0, "active": 1,
                         "first_seen_at": mc["created_at"], "last_seen_at": mc["created_at"],
                         "department_type": None, "department_name_el": mc["department_label"],
                         "links": [], "sources": ([{"source_url": mc["source_url"], "source_type": "MANUAL",
                                                    "source_title": "Χειροκίνητη καταχώριση", "evidence_text": None,
                                                    "extracted_at": mc["created_at"], "source_publication_date": None}]
                                                  if mc["source_url"] else []),
                         "origin": "MANUAL", "_ckey": mc["ckey"]})

    phone_counts = Counter((c["municipality_id"], c.get("normalized_phone")) for c in contacts if c.get("normalized_phone"))
    email_counts = Counter((c["municipality_id"], c.get("normalized_email")) for c in contacts if c.get("normalized_email"))
    out_contacts = []
    for raw in contacts:
        m = by_id[raw["municipality_id"]]
        key = raw.get("_ckey") or intel.contact_key(raw)
        o = overrides.get((m["official_code"], key))
        c = _apply_fields(raw, o)
        c["key"] = key
        c["official_code"] = m["official_code"]
        c["overlay"] = o
        if c.get("normalized_email") and c["normalized_email"] in base["suppressed"]:
            c["do_not_contact"] = 1
        i = intel.analyse(c, m, hosts[m["id"]], o, phone_counts, now)
        c["intel"] = asdict(i)
        c["intel"]["shared_email_with"] = max(0, email_counts.get((c["municipality_id"], c.get("normalized_email")), 1) - 1) if c.get("normalized_email") else 0
        c["eligible"] = intel.eligible(c)
        c["review_state"] = (o or {}).get("status") or ("CONFIRMED" if c.get("manually_verified") else "UNREVIEWED")
        c["approved_outreach"] = bool((o or {}).get("approved_outreach"))
        c["dnc"] = bool(c.get("do_not_contact") or (o or {}).get("do_not_contact"))
        c["notes"] = [n for n in notes["contact"] if n["official_code"] == m["official_code"] and n["ckey"] == key]
        out_contacts.append(c)

    by_muni = defaultdict(list)
    for c in out_contacts:
        by_muni[c["municipality_id"]].append(c)
    for m in munis:
        cs = by_muni.get(m["id"], [])
        pref = preferred.get(m["official_code"], {})
        rec = intel.recommend(cs, pref)
        recommended_keys = {r["primary"] for r in rec.values() if r["primary"]}
        for c in cs:
            c["recommended_for"] = [role for role, r in rec.items() if r["primary"] == c["key"]]
            c["preferred_for"] = [role for role, k in pref.items() if k == c["key"]]
        m["recommendations"] = rec
        m["contact_count"] = len(cs)
        m["unique_emails"] = len({c["normalized_email"] for c in cs if c.get("normalized_email")})
        m["unique_phones"] = len({c["normalized_phone"] for c in cs if c.get("normalized_phone")})
        m["recommended_count"] = len({r["primary"] for role, r in rec.items() if r["primary"] and role in PRIORITY_ROLES})
        m["covered_roles"] = [r for r in PRIORITY_ROLES if rec[r]["primary"]]
        m["missing_roles"] = [r for r in PRIORITY_ROLES if not rec[r]["primary"]]
        conf = [c["intel"]["confidence"] for c in cs if c["key"] in recommended_keys]
        m["recommended_confidence"] = round(sum(conf) / len(conf)) if conf else None
        m["searched"] = m["discovery_status"] in ("COMPLETED", "PARTIAL", "FAILED") or bool(cs)
        m["commercial_status"] = states.get(m["official_code"], "NOT_CONTACTED")
        m["notes"] = [n for n in notes["municipality"] if n["official_code"] == m["official_code"]]
        m["document_candidates"] = [k for k in cands["kept"] if k["official_code"] == m["official_code"]]
        m["document_rejections"] = [k for k in cands["rejected"] if k["official_code"] == m["official_code"]]
        m["refresh_runs"] = [r for r in runs if r["official_code"] == m["official_code"]]
        m["discovery_runs"] = [r for r in base["discovery_runs"] if r["municipality_id"] == m["id"]]
        m["procurement_links"] = [r for r in base["procurement_links"] if r["municipality_id"] == m["id"]]
        m["registry_sources"] = [r for r in base["registry_sources"] if r["municipality_id"] == m["id"]]
        m["supplier_suspects"] = sum(c["intel"]["supplier_suspect"] for c in cs)
        m["review_needed"] = sum(c["verification_status"] == "NEEDS_REVIEW" and c["review_state"] == "UNREVIEWED" for c in cs)
    return {"municipalities": munis, "contacts": out_contacts,
            "inactive_contacts": sum(1 for c in base["contacts"] if c.get("active") == 0), "coverage": coverage(munis, out_contacts),
            "generated_at": now.isoformat(timespec="seconds"), "database_file": base["database_file"],
            "database_modified": base["database_modified"], "overlay_file": str(ov.path)}


def coverage(munis: list[dict], contacts: list[dict]) -> dict:
    searched = [m for m in munis if m["searched"]]
    def has(role):
        return sum(1 for m in searched if m["recommendations"][role]["primary"])
    return {
        "registered": len(munis),
        "with_afm": sum(1 for m in munis if m.get("afm")),
        "with_website": sum(1 for m in munis if m.get("website")),
        "with_general_email": sum(1 for m in munis if m.get("general_email")),
        "searched": len(searched),
        "completed": sum(1 for m in munis if m["discovery_status"] == "COMPLETED"),
        "partial": sum(1 for m in munis if m["discovery_status"] == "PARTIAL"),
        "with_contacts": sum(1 for m in munis if m["contact_count"]),
        "roles": {r: has(r) for r in intel.PRIMARY + intel.SECONDARY},
        "all_primary": sum(1 for m in searched if not m["missing_roles"]),
        "contacts": len(contacts),
        "unique_emails": len({(c["municipality_id"], c["normalized_email"]) for c in contacts if c.get("normalized_email")}),
        "recommended": sum(m["recommended_count"] for m in munis),
        "review_needed": sum(m["review_needed"] for m in munis),
        "approved_outreach": sum(1 for c in contacts if c["approved_outreach"]),
        "confirmed": sum(1 for c in contacts if c["review_state"] in ("CONFIRMED", "CORRECTED")),
    }


def load(ov: Overlay | None = None) -> dict:
    return build(intel.load_base(municipalities_db()), ov or Overlay())
