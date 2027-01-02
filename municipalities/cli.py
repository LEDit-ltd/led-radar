"""Command line: python -m municipalities.cli <command>   (see MUNICIPALITIES_README.md)"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import discovery, exporter, kimdis, procurement_matcher, registry
from .config import FEEDS_DIR, Config
from .database import make_engine, migrate, session_factory
from .email_validator import MxChecker, validate
from .models import Contact, Municipality, MunicipalityAlias, Suppression
from .normalizer import municipality_key, norm, normalize_email


def find_municipality(s: Session, text: str) -> tuple[Municipality | None, list[Municipality]]:
    """(the municipality, []) or (None, suggestions). Accepts 'Ιλίου', 'Δήμος Ιλίου', 'Ηρακλείου Κρήτης'."""
    key = municipality_key(text)
    ms = list(s.scalars(select(Municipality).where(Municipality.active)))
    alias: dict[int, set[str]] = {m.id: {m.normalized_name} for m in ms}
    for a in s.scalars(select(MunicipalityAlias).where(MunicipalityAlias.verified)):
        alias.get(a.municipality_id, set()).add(a.alias)
    exact = [m for m in ms if key in alias[m.id]]
    if not exact:  # name followed by the region: 'ΗΡΑΚΛΕΙΟΥ ΚΡΗΤΗΣ'
        exact = [m for m in ms for a in alias[m.id] if key.startswith(a + " ")
                 and key[len(a) + 1:] in (norm(m.region), norm(m.regional_unit))]
    if len(exact) == 1:
        return exact[0], []
    if exact:
        return None, exact
    ranked = sorted(ms, key=lambda m: -max(SequenceMatcher(None, key, a).ratio() for a in alias[m.id]))
    return None, ranked[:3]


def label(m: Municipality) -> str:
    return f"{m.name_el} ({m.region}, Π.Ε. {m.regional_unit})"


def cmd_init_db(cfg, make, args):
    print(f"Βάση έτοιμη: {make.kw['bind'].url.render_as_string(hide_password=True)}")


def cmd_import_registry(cfg, make, args):
    with make() as s:
        r = registry.import_registry(cfg, s, with_kimdis=not args.no_kimdis)
    n = r["imported"]
    print(f"\nΕπίσημο σύνολο (ΕΛΣΤΑΤ): {r['authoritative_total']} | στη βάση: {n} "
          f"({r['created']} νέοι, {r['updated']} ενημερώθηκαν) | περιφέρειες: {len(r['regions'])}")
    for f, c in r["fields"].items():
        print(f"  {f:<16}{c:>4}/{n}")
    for k, v in r["unmatched"].items():
        if v:
            print(f"  ΧΩΡΙΣ ΑΝΤΙΣΤΟΙΧΙΣΗ {k}: {', '.join(v)}")
    print(f"Αναφορά κάλυψης: {r['path']}")


def cmd_discover(cfg, make, args):
    with make() as s:
        ids: list[int] = []
        if args.resume:
            ids = discovery.pending(s)
        elif args.municipality:
            for t in args.municipality:
                m, options = find_municipality(s, t)
                if m is None:
                    print(f"Δεν βρέθηκε ακριβώς ο δήμος «{t}». Μήπως: " + " · ".join(map(label, options)))
                    return 2
                ids.append(m.id)
        else:
            q = select(Municipality).where(Municipality.active).order_by(Municipality.last_checked_at.is_not(None),
                                                                         Municipality.last_checked_at, Municipality.id)
            ms = list(s.scalars(q))
            if args.region:
                want = norm(args.region)
                ms = [m for m in ms if want in norm(m.region)]
                if not ms:
                    print(f"Άγνωστη περιφέρεια «{args.region}».")
                    return 2
            elif not args.limit and not args.all:
                print("Διάλεξε --municipality, --region, --limit, --all ή --resume.")
                return 2
            ids = [m.id for m in (ms[:args.limit] if args.limit else ms)]
    if len(ids) > 70 and not args.yes:
        print(f"Αυτό θα επισκεφθεί {len(ids)} ιστοσελίδες δήμων. Αν είσαι σίγουρος, πρόσθεσε --yes.")
        return 2
    if not ids:
        print("Δεν υπάρχει κάτι σε εκκρεμότητα.")
        return 0
    if args.max_pages:
        cfg.max_pages = min(args.max_pages, 100)
    start = time.time()
    print(f"Αναζήτηση επαφών σε {len(ids)} δήμους (έως {cfg.concurrency} μαζί, {cfg.delay:.0f}s μεταξύ αιτημάτων)…")

    def report(done, total, r):
        extra = f" · {len(r['errors'])} προβλήματα" if r["errors"] else ""
        print(f"[{done}/{total}] {time.time() - start:5.0f}s  {r['name']}: {r['status']} · {r['pages']} σελίδες, "
              f"{r['pdfs']} PDF, {r['kimdis']} ΚΗΜΔΗΣ · {r['found']} επαφές ({r['new']} νέες, {r['updated']} άλλαξαν){extra}", flush=True)

    results = discovery.run_all(cfg, make, ids, report, use_cache=not args.refresh)
    if len(results) < len(ids) or any(r["status"] == "INTERRUPTED" for r in results):
        print("Διακόπηκε. Συνέχεια με: python -m municipalities.cli discover --resume")
        return 130
    return 0


def cmd_validate(cfg, make, args):
    mx, changed = MxChecker(cfg, network=not args.offline), 0
    with make() as s:
        blocked = set(s.scalars(select(Suppression.normalized_email)))
        hosts: dict[int, set[str]] = {}
        contacts = list(s.scalars(select(Contact)))
        for c in contacts:
            if c.municipality_id not in hosts:
                hosts[c.municipality_id] = discovery.official_hosts(s, c.municipality)
            changed += validate(c, hosts[c.municipality_id], mx, blocked, cfg.stale_days)
        s.commit()
    print(f"Ελέγχθηκαν {len(contacts)} επαφές, άλλαξαν {changed}.")


def cmd_match(cfg, make, args):
    feeds = feeds_dir(cfg, args)
    notices = procurement_matcher.load_notices(feeds)
    if args.kimdis:
        import main_app  # the Radar's own relevance rules, so that both lists agree
        found = kimdis.market_records(kimdis.Kimdis(cfg), main_app.relevance, 60, list(main_app.DISPLAY_CPVS))
        known = {n.key for n in found}
        notices = [n for n in notices if n.key not in known] + found  # the direct record has the ΑΦΜ
    with make() as s:
        r = procurement_matcher.match_all(s, notices)
    print(f"Πηγή: {feeds}\n{r['notices']} εγγραφές, {r['municipal']} από δήμους: {r['confirmed']} αντιστοιχίσεις, "
          f"{r['review']} για έλεγχο, {r['new_links']} νέες.")
    print(f"Στη βάση: {r['links']} εγγραφές = {r['procurements']} ξεχωριστές προμήθειες. "
          + ", ".join(f"{exporter.STAGE_EL[k]}: {v}" for k, v in r["stages"].items()))
    if r["unmatched"]:
        print("Χωρίς αντιστοίχιση: " + ", ".join(sorted(set(r["unmatched"]))))


def feeds_dir(cfg: Config, args) -> Path:
    if getattr(args, "live", False):
        return procurement_matcher.download_live(cfg)
    return FEEDS_DIR


def cmd_export(cfg, make, args):
    with make() as s:
        try:
            print(f"Excel: {exporter.export(cfg, s, Path(args.output) if args.output else None)}")
        except PermissionError as e:
            print(f"Το αρχείο είναι ανοιχτό στο Excel. Κλείσ' το και ξαναδοκίμασε.\n{e.filename}")
            return 1


def cmd_stats(cfg, make, args):
    with make() as s:
        st = exporter.statistics(s)
    print(f"Δήμοι: {st['municipalities']} | με ιστοσελίδα: {st['with_website']} | ελέγχθηκαν: {st['checked']}")
    print(f"Με ΑΦΜ: {st['with_afm']} | ΚΗΜΔΗΣ: {st['with_kimdis']} | Διαύγεια: {st['with_diavgeia']} | "
          f"μοναδικά τηλέφωνα: {st['unique_phones']}")
    print(f"Επαφές: {st['contacts']} | μοναδικά email: {st['unique_emails']} | μόνο τηλέφωνο: {st['phone_only']} | "
          f"για έλεγχο: {st['needs_review']} | τηλέφωνα σε πολλές επαφές: {st['shared_phones']}")
    print(f"Και τα 4 βασικά τμήματα: {st['all_four']} δήμοι\n\n{'Τμήμα':<28}{'δήμοι με email':>15}{'επιβεβαιωμένα':>15}")
    for t, n in st["emails_by_department"].items():
        print(f"{exporter.DEP_EL[t]:<28}{n:>15}{st['confirmed_by_department'][t]:>15}")


def cmd_suppress(cfg, make, args):
    e = normalize_email(args.email)
    if not e:
        print("Μη έγκυρο email.")
        return 2
    with make() as s:
        if not s.scalar(select(Suppression).where(Suppression.normalized_email == e)):
            s.add(Suppression(normalized_email=e, reason=args.reason))
        for c in s.scalars(select(Contact).where(Contact.normalized_email == e)):
            c.do_not_contact, c.verification_status = True, "SUPPRESSED"
        s.commit()
    print(f"Αποκλείστηκε: {e}")


def cmd_verify(cfg, make, args):
    with make() as s:
        c = s.get(Contact, args.contact_id)
        if c is None:
            print("Δεν υπάρχει τέτοια επαφή (ο αριθμός είναι στη στήλη Α/Α του Excel).")
            return 2
        c.manually_verified = not args.undo
        c.verification_status = "DISCOVERED" if args.undo else "MANUALLY_VERIFIED"
        s.commit()
        print(f"{c.email or c.phone}: {c.verification_status}")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m municipalities.cli", description="Βάση δήμων και δημόσιων επαφών.")
    sub = p.add_subparsers(dest="command", required=True)

    def add(name, func, text):
        x = sub.add_parser(name, help=text)
        x.set_defaults(func=func)
        return x

    add("init-db", cmd_init_db, "δημιουργία / αναβάθμιση της βάσης")
    x = add("import-registry", cmd_import_registry, "εισαγωγή όλων των δήμων από τις επίσημες πηγές")
    x.add_argument("--no-kimdis", action="store_true", help="χωρίς τους κωδικούς ΚΗΜΔΗΣ (πιο γρήγορο)")
    x = add("discover", cmd_discover, "αναζήτηση επαφών στις ιστοσελίδες των δήμων")
    g = x.add_mutually_exclusive_group()
    g.add_argument("--municipality", action="append", metavar="ΟΝΟΜΑ", help="μπορεί να δοθεί πολλές φορές")
    g.add_argument("--region")
    g.add_argument("--all", action="store_true")
    g.add_argument("--resume", action="store_true", help="συνέχεια αναζήτησης που διακόπηκε")
    x.add_argument("--limit", type=int)
    x.add_argument("--max-pages", type=int)
    x.add_argument("--refresh", action="store_true", help="αγνόησε τις αποθηκευμένες σελίδες")
    x.add_argument("--yes", action="store_true", help="επιβεβαίωση για πάνω από 70 δήμους")
    x = add("validate", cmd_validate, "επανέλεγχος κατάστασης και βαθμού όλων των επαφών")
    x.add_argument("--offline", action="store_true", help="χωρίς έλεγχο DNS")
    x = add("match-procurement", cmd_match, "σύνδεση δήμων με διαγωνισμούς και αναθέσεις του Radar")
    x.add_argument("--live", action="store_true", help="από το δημοσιευμένο feed αντί για το docs/")
    x.add_argument("--kimdis", action="store_true",
                   help="και απευθείας από το ΚΗΜΔΗΣ: αιτήματα, προσκλήσεις, αναθέσεις, συμβάσεις (με ΑΦΜ φορέα)")
    x = add("export", cmd_export, "εξαγωγή σε Excel")
    x.add_argument("--output")
    add("stats", cmd_stats, "στατιστικά")
    x = add("suppress", cmd_suppress, "να μη γίνει ποτέ επαφή με αυτό το email")
    x.add_argument("email")
    x.add_argument("--reason")
    x = add("verify", cmd_verify, "σήμανση επαφής ως επαληθευμένης από άνθρωπο")
    x.add_argument("contact_id", type=int)
    x.add_argument("--undo", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = parser().parse_args(argv)
    cfg = Config()
    migrate(cfg)  # creates the database on first use
    logging.basicConfig(filename=cfg.log_dir / "municipalities.log", level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s", force=True)
    engine = make_engine(cfg)
    try:
        return args.func(cfg, session_factory(engine), args) or 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
