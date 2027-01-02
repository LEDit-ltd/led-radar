"""Read-only audit of the municipality contact data (Phase 2, item 1).

python radar_v2/services/contact_audit.py            -> writes JSON + Markdown to %LOCALAPPDATA%\\LEDitRadar\\radar_v2\\reports
Nothing is deleted or modified; the municipalities database is opened with mode=ro.
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import contact_model  # noqa: E402
import intel  # noqa: E402
from overlay import Overlay  # noqa: E402


def report_dir() -> Path:
    d = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LEDitRadar" / "radar_v2" / "reports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def audit(base: dict, model: dict) -> dict:
    raw = base["contacts"]
    active = [c for c in raw if c.get("active") != 0]
    cs = [c for c in model["contacts"] if c.get("origin") == "DISCOVERY" and not c.get("missing_from_source")]
    munis = {m["id"]: m for m in model["municipalities"]}

    phone_groups = defaultdict(list)
    for c in active:
        if c.get("normalized_phone"):
            phone_groups[(c["municipality_id"], c["normalized_phone"])].append(c)
    email_munis = defaultdict(set)
    for c in active:
        if c.get("normalized_email"):
            email_munis[c["normalized_email"]].add(c["municipality_id"])

    with_hint = [c for c in cs if intel.local_hint(c.get("email"))]
    agree = [c for c in with_hint if not c["intel"]["hint_disagrees"]]
    targeted = [c for c in cs if c["intel"]["tier"] in (1, 2)]
    relevant = [c for c in cs if c["eligible"] and c["intel"]["tier"] in (1, 2) and c["intel"]["relevance"] >= 50]

    per_muni = []
    for mid, m in sorted(munis.items(), key=lambda x: -x[1]["contact_count"]):
        mine = [c for c in active if c["municipality_id"] == mid]
        if not mine:
            continue
        src = Counter()
        for c in mine:
            for s in {s["source_url"] for s in c["sources"]}:
                src[s] += 1
        top_url, top_n = src.most_common(1)[0] if src else (None, 0)
        roles = Counter(c["intel"]["role"] for c in cs if c["municipality_id"] == mid)
        per_muni.append({
            "municipality": m["name_el"], "official_code": m["official_code"], "contacts": len(mine),
            "unique_emails": len({c["normalized_email"] for c in mine if c.get("normalized_email")}),
            "unique_phones": len({c["normalized_phone"] for c in mine if c.get("normalized_phone")}),
            "no_email": sum(1 for c in mine if not c.get("email")), "no_phone": sum(1 for c in mine if not c.get("phone")),
            "sources": len(src), "largest_source": top_url, "largest_source_contacts": top_n,
            "largest_source_share": round(100 * top_n / len(mine)) if mine else 0,
            "roles": dict(roles.most_common()), "tier1": sum(1 for c in cs if c["municipality_id"] == mid and c["intel"]["tier"] == 1),
            "other": roles.get("OTHER", 0),
            "recommended": m["recommended_count"], "missing_priority": m["missing_roles"],
        })

    status = Counter(c["verification_status"] for c in active)
    off_domain = [{"municipality": munis[c["municipality_id"]]["name_el"], "email": c["email"], "domain": c["intel"]["domain"],
                   "status": c["verification_status"], "role": c["intel"]["role"],
                   "flags": [f for f, on in (("third_party", c["intel"]["third_party"]), ("supplier", c["intel"]["supplier_suspect"]),
                                             ("personal", c["intel"]["personal"])) if on]}
                  for c in cs if c.get("email") and c["intel"]["domain"] != "OFFICIAL"]
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "database_file": base["database_file"], "database_modified": base["database_modified"],
        "totals": {
            "contacts_in_database": len(raw), "active": len(active), "inactive": len(raw) - len(active),
            "unique_emails": len({c["normalized_email"] for c in active if c.get("normalized_email")}),
            "unique_phones": len({c["normalized_phone"] for c in active if c.get("normalized_phone")}),
            "missing_email": sum(1 for c in active if not c.get("email")),
            "missing_phone": sum(1 for c in active if not c.get("phone")),
            "missing_both": sum(1 for c in active if not c.get("email") and not c.get("phone")),
            "manually_verified": sum(1 for c in active if c.get("manually_verified")),
            "do_not_contact": sum(1 for c in active if c.get("do_not_contact")),
        },
        "verification_status": dict(status.most_common()),
        "official_source": status.get("OFFICIAL_SOURCE_CONFIRMED", 0),
        "needs_review": status.get("NEEDS_REVIEW", 0),
        "duplicates": {
            "phones_shared_within_municipality": sum(1 for g in phone_groups.values() if len(g) > 1),
            "contacts_sharing_a_phone": sum(len(g) for g in phone_groups.values() if len(g) > 1),
            "emails_in_several_municipalities": sum(1 for v in email_munis.values() if len(v) > 1),
            "contacts_linked_to_several_departments": sum(1 for c in active if len({l["department_type"] for l in c["links"]}) > 1),
            "note": "Ο μοναδικός δείκτης (δήμος, email) αποκλείει διπλές εγγραφές email. Τα κοινά τηλέφωνα είναι συνήθως κεντρικά τηλεφωνικά κέντρα ή γραμματείες με πολλά email.",
        },
        "contact_type": dict(Counter(c.get("contact_type") for c in active).most_common()),
        "source_types": dict(Counter(s["source_type"] for c in active for s in {(x["source_type"], x["source_url"]): x for x in c["sources"]}.values()).most_common()),
        "evidence_levels": dict(Counter(l["evidence_level"] for c in active for l in c["links"]).most_common()),
        "classification": {
            "contacts_with_email_hint": len(with_hint), "agree_with_hint": len(agree),
            "agreement_pct": round(100 * len(agree) / len(with_hint)) if with_hint else None,
            "targeted_with_explicit_evidence": sum(1 for c in targeted if c["intel"]["explicit"]),
            "targeted": len(targeted),
            "explicit_pct": round(100 * sum(1 for c in targeted if c["intel"]["explicit"]) / len(targeted)) if targeted else None,
            "disagreements": [{"email": c["email"], "assigned": c["intel"]["role"], "email_suggests": intel.local_hint(c["email"])}
                              for c in with_hint if c["intel"]["hint_disagrees"]],
            "deputy_mayor_mismatches": [{"email": c.get("email"), "phone": c.get("phone"), "assigned": c["intel"]["role"],
                                         "reason": c["intel"]["role_mismatch"]} for c in cs if c["intel"]["role_mismatch"]],
            "method": "Σύγκριση του τμήματος που έδωσε ο ταξινομητής με (α) λέξεις-κλειδιά στο τοπικό μέρος του email και (β) ρητή αναφορά του τμήματος στο κείμενο δίπλα στην επαφή. Δεν είναι ανθρώπινος έλεγχος· είναι δείκτης συνέπειας.",
        },
        "tiers": dict(Counter(intel.TIER_LABEL[c["intel"]["tier"]] for c in cs)),
        "roles": dict(Counter(intel.ROLE[c["intel"]["role"]]["label"] for c in cs).most_common()),
        "relevance": {
            "relevant": len(relevant), "unrelated_or_low": len(cs) - len(relevant),
            "rule": "Σχετική = κύριο ή δευτερεύον τμήμα, εμπορική συνάφεια ≥ 50, όχι προμηθευτής/τρίτος/απορριφθείσα.",
        },
        "off_domain_emails": off_domain,
        "supplier_suspects": [x for x in off_domain if "supplier" in x["flags"]],
        "third_parties": [x for x in off_domain if "third_party" in x["flags"]],
        "per_municipality": per_muni,
        "reconciliation": {
            "status_sum": sum(status.values()), "per_municipality_sum": sum(p["contacts"] for p in per_muni),
            "active": len(active), "ok": sum(status.values()) == len(active) == sum(p["contacts"] for p in per_muni),
            "coverage": model["coverage"],
        },
    }


def markdown(a: dict) -> str:
    t = a["totals"]
    L = [f"# Έλεγχος επαφών δήμων — {a['generated_at']}", "",
         f"Βάση: `{a['database_file']}` (τροποποίηση {a['database_modified']}). Ανάγνωση μόνο· καμία διαγραφή.", "",
         "## Σύνολα", "",
         f"- Επαφές στη βάση: **{t['contacts_in_database']}** (ενεργές {t['active']}, ανενεργές {t['inactive']})",
         f"- Μοναδικά email: **{t['unique_emails']}** · μοναδικά τηλέφωνα: **{t['unique_phones']}**",
         f"- Χωρίς email: {t['missing_email']} · χωρίς τηλέφωνο: {t['missing_phone']} · χωρίς τίποτα: {t['missing_both']}",
         f"- Από επίσημη πηγή: {a['official_source']} · χρειάζονται έλεγχο: {a['needs_review']} · επαληθευμένες από άνθρωπο: {t['manually_verified']}",
         f"- Καταστάσεις: {a['verification_status']}", "",
         "## Διπλότυπα", "",
         f"- Τηλέφωνα κοινά σε πολλές επαφές του ίδιου δήμου: {a['duplicates']['phones_shared_within_municipality']} ({a['duplicates']['contacts_sharing_a_phone']} επαφές)",
         f"- Email σε περισσότερους από έναν δήμους: {a['duplicates']['emails_in_several_municipalities']}",
         f"- Επαφές συνδεδεμένες με πολλά τμήματα: {a['duplicates']['contacts_linked_to_several_departments']}",
         f"- {a['duplicates']['note']}", "",
         "## Ακρίβεια ταξινόμησης τμημάτων", "",
         f"- Συμφωνία με το email: {a['classification']['agree_with_hint']}/{a['classification']['contacts_with_email_hint']} ({a['classification']['agreement_pct']}%)",
         f"- Στοχευμένες επαφές με ρητή αναφορά τμήματος: {a['classification']['targeted_with_explicit_evidence']}/{a['classification']['targeted']} ({a['classification']['explicit_pct']}%)",
         f"- Μέθοδος: {a['classification']['method']}", ""]
    for d in a["classification"]["disagreements"]:
        L.append(f"  - {d['email']}: ταξινομήθηκε {d['assigned']}, το email δείχνει {d['email_suggests']}")
    for d in a["classification"]["deputy_mayor_mismatches"]:
        L.append(f"  - {d['email'] or d['phone']}: {d['assigned']} — {d['reason']}")
    L += ["", "## Εμπορική συνάφεια", "",
          f"- Σχετικές με LEDit: **{a['relevance']['relevant']}** · άσχετες ή χαμηλές: {a['relevance']['unrelated_or_low']}",
          f"- Κανόνας: {a['relevance']['rule']}", f"- Βαθμίδες: {a['tiers']}", "",
          "## Email εκτός domain δήμου", ""]
    for x in a["off_domain_emails"]:
        L.append(f"- {x['municipality']}: {x['email']} ({x['domain']}, {x['status']}) {' '.join(x['flags'])}")
    L += ["", f"Πιθανοί προμηθευτές ως επαφές δήμου: **{len(a['supplier_suspects'])}** · σύλλογοι/τρίτοι: **{len(a['third_parties'])}**", "",
          "## Ανά δήμο", "", "| Δήμος | Επαφές | Email | Τηλ. | Μεγαλύτερη πηγή | % | Λοιπά | Κύρια |", "|---|---|---|---|---|---|---|---|"]
    for p in a["per_municipality"]:
        L.append(f"| {p['municipality']} | {p['contacts']} | {p['unique_emails']} | {p['unique_phones']} | {p['largest_source']} | {p['largest_source_share']}% | {p['other']} | {p['tier1']} |")
    r = a["reconciliation"]
    L += ["", "## Συμφωνία με τον πίνακα", "",
          f"- Άθροισμα καταστάσεων {r['status_sum']} = ενεργές {r['active']} = άθροισμα δήμων {r['per_municipality_sum']}: **{'ΝΑΙ' if r['ok'] else 'ΟΧΙ'}**",
          f"- Κάλυψη: {r['coverage']}"]
    return "\n".join(L)


def main() -> None:
    base = intel.load_base(contact_model.municipalities_db())
    model = contact_model.build(base, Overlay())
    a = audit(base, model)
    d = report_dir()
    (d / "contact_audit.json").write_text(json.dumps(a, ensure_ascii=False, indent=2), encoding="utf-8")
    (d / "contact_audit.md").write_text(markdown(a), encoding="utf-8")
    print(markdown(a))
    print(f"\n-> {d / 'contact_audit.md'}")


if __name__ == "__main__":
    main()
