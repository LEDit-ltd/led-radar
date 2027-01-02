"""LEDit Radar 2.0 private overlay database (user decisions about municipality contacts).

Lives in %APPDATA%\\LEDitRadar\\radar_v2\\contact_intel.sqlite, never inside the repository.
The municipalities database is never written; every manual decision is stored here, keyed by
  (official_code, contact key)   contact key = e:<normalized email> | p:<normalized phone> | m:<uuid>
so it survives a rebuild of the base database and always wins over automatic discovery.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1

STATUSES = {"CONFIRMED", "CORRECTED", "REJECTED", "OUTDATED", "UNREVIEWED"}
EDITABLE = ("contact_name", "job_title", "email", "phone", "department_label")
ROLE_KEYS = {"PROTOCOL", "PROCUREMENT", "SPORTS", "DEPUTY_MAYOR_SPORTS", "TECHNICAL_SERVICES", "SPORTS_FACILITIES",
             "MAYOR", "FINANCE", "EDUCATION", "CULTURE", "DEPUTY_MAYOR_TECHNICAL", "MUNICIPAL_WORKS", "ADMINISTRATION",
             "OTHER"}
COMMERCIAL = {"NOT_CONTACTED", "RESEARCHING", "CONTACTED", "MEETING", "OFFER_SENT", "CUSTOMER", "NOT_INTERESTED"}

MIGRATIONS = {
    1: """
    create table contact_overrides(
        official_code text not null, ckey text not null,
        status text not null default 'UNREVIEWED',
        fields text not null default '{}',          -- corrected values (json)
        role text,                                  -- manual commercial role
        do_not_contact integer not null default 0,
        approved_outreach integer not null default 0, -- separate from recommendation; never automatic
        updated_at text not null,
        primary key (official_code, ckey));
    create table manual_contacts(
        official_code text not null, ckey text not null,
        contact_name text, job_title text, email text, phone text, department_label text, role text,
        source_url text, created_at text not null,
        primary key (official_code, ckey));
    create table preferred(
        official_code text not null, role text not null, ckey text not null, updated_at text not null,
        primary key (official_code, role));
    create table contact_notes(id integer primary key, official_code text not null, ckey text not null,
        body text not null, created_at text not null);
    create table municipality_notes(id integer primary key, official_code text not null, body text not null,
        created_at text not null);
    create table municipality_state(official_code text primary key, commercial_status text not null,
        updated_at text not null);
    create table history(id integer primary key, at text not null, official_code text not null, ckey text,
        action text not null, before text, after text, origin text not null default 'user');
    create table doc_candidates(
        official_code text not null, ckey text not null, email text, phone text, department_type text,
        evidence text, source_url text, reference text, page integer, decision text not null default 'PENDING',
        found_at text not null, primary key (official_code, ckey, reference));
    create table doc_rejections(official_code text not null, email text, reason text, reference text,
        source_url text, found_at text not null);
    create table refresh_runs(id integer primary key, official_code text not null, started_at text not null,
        finished_at text, status text not null, summary text);
    create index history_by_code on history(official_code, ckey);
    """,
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def default_path() -> Path:
    base = Path(os.environ.get("LEDIT_RADAR_V2_DATA") or Path(os.environ.get("APPDATA", Path.home())) / "LEDitRadar" / "radar_v2")
    return base / "contact_intel.sqlite"


class Overlay:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or default_path())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("pragma journal_mode=wal")
        self.db.execute("pragma foreign_keys=on")
        self.migrate()

    # ------------------------------------------------------------- schema
    def version(self) -> int:
        self.db.execute("create table if not exists schema_version(version integer not null)")
        r = self.db.execute("select max(version) from schema_version").fetchone()[0]
        return r or 0

    def backup(self, tag: str) -> Path | None:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return None
        bdir = self.path.parent / "backups"
        bdir.mkdir(exist_ok=True)
        dest = bdir / f"{self.path.stem}-{tag}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.sqlite"
        with sqlite3.connect(dest) as out:
            self.db.backup(out)
        return dest

    def migrate(self) -> list[Path]:
        made = []
        cur = self.version()
        for v in sorted(k for k in MIGRATIONS if k > cur):
            has_tables = self.db.execute("select count(*) from sqlite_master where type='table' and name!='schema_version'").fetchone()[0]
            if has_tables:
                b = self.backup(f"before-v{v}")
                if b:
                    made.append(b)
            with self.db:
                self.db.executescript(MIGRATIONS[v])
                self.db.execute("insert into schema_version(version) values (?)", (v,))
        return made

    # ------------------------------------------------------------- reads
    def overrides(self) -> dict[tuple[str, str], dict]:
        out = {}
        for r in self.db.execute("select * from contact_overrides"):
            d = dict(r)
            d["fields"] = json.loads(d["fields"] or "{}")
            out[(d["official_code"], d["ckey"])] = d
        return out

    def manual(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("select * from manual_contacts order by created_at")]

    def preferred(self) -> dict[str, dict[str, str]]:
        out: dict[str, dict[str, str]] = {}
        for r in self.db.execute("select * from preferred"):
            out.setdefault(r["official_code"], {})[r["role"]] = r["ckey"]
        return out

    def notes(self, official_code: str | None = None) -> dict:
        q = " where official_code=?" if official_code else ""
        a = (official_code,) if official_code else ()
        return {
            "contact": [dict(r) for r in self.db.execute(f"select * from contact_notes{q} order by created_at desc", a)],
            "municipality": [dict(r) for r in self.db.execute(f"select * from municipality_notes{q} order by created_at desc", a)],
        }

    def states(self) -> dict[str, str]:
        return {r["official_code"]: r["commercial_status"] for r in self.db.execute("select * from municipality_state")}

    def history(self, official_code: str | None = None, ckey: str | None = None, limit: int = 500) -> list[dict]:
        sql, a = "select * from history where 1=1", []
        if official_code:
            sql += " and official_code=?"; a.append(official_code)
        if ckey:
            sql += " and ckey=?"; a.append(ckey)
        rows = [dict(r) for r in self.db.execute(sql + " order by id desc limit ?", (*a, limit))]
        for r in rows:
            for k in ("before", "after"):
                r[k] = json.loads(r[k]) if r[k] else None
        return rows

    def candidates(self, official_code: str | None = None) -> dict:
        q = " where official_code=?" if official_code else ""
        a = (official_code,) if official_code else ()
        return {"kept": [dict(r) for r in self.db.execute(f"select * from doc_candidates{q} order by found_at desc", a)],
                "rejected": [dict(r) for r in self.db.execute(f"select * from doc_rejections{q} order by found_at desc", a)]}

    def runs(self, official_code: str | None = None) -> list[dict]:
        q = " where official_code=?" if official_code else ""
        a = (official_code,) if official_code else ()
        rows = [dict(r) for r in self.db.execute(f"select * from refresh_runs{q} order by id desc", a)]
        for r in rows:
            r["summary"] = json.loads(r["summary"]) if r["summary"] else None
        return rows

    # ------------------------------------------------------------- writes (all with history)
    def _log(self, code: str, ckey: str | None, action: str, before, after, origin="user"):
        self.db.execute("insert into history(at, official_code, ckey, action, before, after, origin) values (?,?,?,?,?,?,?)",
                        (now(), code, ckey, action, json.dumps(before, ensure_ascii=False) if before is not None else None,
                         json.dumps(after, ensure_ascii=False) if after is not None else None, origin))

    def _get_override(self, code: str, ckey: str) -> dict | None:
        r = self.db.execute("select * from contact_overrides where official_code=? and ckey=?", (code, ckey)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["fields"] = json.loads(d["fields"] or "{}")
        return d

    def _put_override(self, code: str, ckey: str, d: dict):
        self.db.execute("""insert into contact_overrides(official_code, ckey, status, fields, role, do_not_contact,
                           approved_outreach, updated_at) values (?,?,?,?,?,?,?,?)
                           on conflict(official_code, ckey) do update set status=excluded.status, fields=excluded.fields,
                           role=excluded.role, do_not_contact=excluded.do_not_contact,
                           approved_outreach=excluded.approved_outreach, updated_at=excluded.updated_at""",
                        (code, ckey, d["status"], json.dumps(d["fields"], ensure_ascii=False), d.get("role"),
                         int(bool(d.get("do_not_contact"))), int(bool(d.get("approved_outreach"))), now()))

    def contact_action(self, code: str, ckey: str, action: str, payload: dict | None = None) -> dict:
        payload = payload or {}
        with self.db:
            before = self._get_override(code, ckey)
            d = dict(before) if before else {"status": "UNREVIEWED", "fields": {}, "role": None, "do_not_contact": 0,
                                             "approved_outreach": 0}
            d["fields"] = dict(d["fields"])
            if action == "confirm":
                d["status"] = "CONFIRMED"
            elif action == "correct":
                fields = {k: (str(v).strip() if v is not None else None) for k, v in (payload.get("fields") or {}).items() if k in EDITABLE}
                if not fields and not payload.get("role"):
                    raise ValueError("Δεν δόθηκαν πεδία για διόρθωση")
                d["fields"].update(fields)
                if payload.get("role"):
                    if payload["role"] not in ROLE_KEYS:
                        raise ValueError("Άγνωστο τμήμα")
                    d["role"] = payload["role"]
                d["status"] = "CORRECTED"
            elif action == "reject":
                d["status"] = "REJECTED"; d["approved_outreach"] = 0
            elif action == "outdated":
                d["status"] = "OUTDATED"; d["approved_outreach"] = 0
            elif action == "reset":
                d["status"] = "UNREVIEWED"
            elif action == "dnc":
                d["do_not_contact"] = 0 if payload.get("value") is False else 1
                if d["do_not_contact"]:
                    d["approved_outreach"] = 0
            elif action == "approve":
                if payload.get("value") is not False:
                    if d["do_not_contact"] or d["status"] in ("REJECTED", "OUTDATED"):
                        raise ValueError("Η επαφή είναι απορριφθείσα, παλιά ή «να μη γίνει επικοινωνία»")
                    d["approved_outreach"] = 1
                else:
                    d["approved_outreach"] = 0
            elif action == "role":
                if payload.get("role") not in ROLE_KEYS:
                    raise ValueError("Άγνωστο τμήμα")
                d["role"] = payload["role"]
            else:
                raise ValueError(f"Άγνωστη ενέργεια {action}")
            self._put_override(code, ckey, d)
            after = self._get_override(code, ckey)
            self._log(code, ckey, action, before, after)
        return after

    def set_preferred(self, code: str, role: str, ckey: str | None) -> None:
        if role not in ROLE_KEYS:
            raise ValueError("Άγνωστο τμήμα")
        with self.db:
            old = self.db.execute("select ckey from preferred where official_code=? and role=?", (code, role)).fetchone()
            if ckey:
                self.db.execute("""insert into preferred values (?,?,?,?) on conflict(official_code, role)
                                   do update set ckey=excluded.ckey, updated_at=excluded.updated_at""", (code, role, ckey, now()))
            else:
                self.db.execute("delete from preferred where official_code=? and role=?", (code, role))
            self._log(code, ckey, "preferred", {"role": role, "ckey": old[0] if old else None}, {"role": role, "ckey": ckey})

    def add_contact(self, code: str, data: dict) -> str:
        from intel import norm_email, norm_phone  # local import keeps this module importable alone
        email, phone = norm_email(data.get("email")), norm_phone(data.get("phone"))
        if not email and not phone:
            raise ValueError("Χρειάζεται email ή τηλέφωνο")
        if email and ("@" not in email or "." not in email.split("@")[-1] or " " in email):
            raise ValueError("Μη έγκυρο email")
        if data.get("role") and data["role"] not in ROLE_KEYS:
            raise ValueError("Άγνωστο τμήμα")
        ckey = "m:" + uuid.uuid4().hex[:12]
        row = {k: (str(data.get(k)).strip() if data.get(k) else None) for k in ("contact_name", "job_title", "department_label", "source_url")}
        with self.db:
            self.db.execute("""insert into manual_contacts(official_code, ckey, contact_name, job_title, email, phone,
                               department_label, role, source_url, created_at) values (?,?,?,?,?,?,?,?,?,?)""",
                            (code, ckey, row["contact_name"], row["job_title"], email, phone, row["department_label"],
                             data.get("role") or "OTHER", row["source_url"], now()))
            self._put_override(code, ckey, {"status": "CONFIRMED", "fields": {}, "role": data.get("role") or "OTHER"})
            self._log(code, ckey, "add", None, {**row, "email": email, "phone": phone, "role": data.get("role") or "OTHER"})
        return ckey

    def add_note(self, code: str, body: str, ckey: str | None = None) -> None:
        body = (body or "").strip()
        if not body:
            raise ValueError("Κενή σημείωση")
        if len(body) > 4000:
            raise ValueError("Η σημείωση είναι πολύ μεγάλη")
        with self.db:
            if ckey:
                self.db.execute("insert into contact_notes(official_code, ckey, body, created_at) values (?,?,?,?)", (code, ckey, body, now()))
            else:
                self.db.execute("insert into municipality_notes(official_code, body, created_at) values (?,?,?)", (code, body, now()))
            self._log(code, ckey, "note", None, {"body": body})

    def set_commercial_status(self, code: str, status: str) -> None:
        if status not in COMMERCIAL:
            raise ValueError("Άγνωστη εμπορική κατάσταση")
        with self.db:
            old = self.db.execute("select commercial_status from municipality_state where official_code=?", (code,)).fetchone()
            self.db.execute("""insert into municipality_state values (?,?,?) on conflict(official_code)
                               do update set commercial_status=excluded.commercial_status, updated_at=excluded.updated_at""",
                            (code, status, now()))
            self._log(code, None, "commercial_status", {"status": old[0] if old else None}, {"status": status})

    # ------------------------------------------------------------- ΚΗΜΔΗΣ document candidates
    def store_candidates(self, code: str, kept: list[dict], rejected: list[dict]) -> None:
        with self.db:
            for h in kept:
                self.db.execute("""insert into doc_candidates(official_code, ckey, email, phone, department_type, evidence,
                                   source_url, reference, page, found_at) values (?,?,?,?,?,?,?,?,?,?)
                                   on conflict(official_code, ckey, reference) do update set evidence=excluded.evidence,
                                   phone=coalesce(excluded.phone, doc_candidates.phone), found_at=excluded.found_at""",
                                (code, h["ckey"], h.get("email"), h.get("phone"), h.get("department_type"), h.get("evidence"),
                                 h.get("source_url"), h.get("reference") or "", h.get("page"), now()))
            self.db.execute("delete from doc_rejections where official_code=?", (code,))
            for r in rejected:
                self.db.execute("insert into doc_rejections values (?,?,?,?,?,?)",
                                (code, r.get("email"), r.get("reason"), r.get("reference"), r.get("source_url"), now()))
            self._log(code, None, "document_scan", None, {"kept": len(kept), "rejected": len(rejected)}, origin="discovery")

    def start_run(self, code: str) -> int:
        with self.db:
            return self.db.execute("insert into refresh_runs(official_code, started_at, status) values (?,?, 'RUNNING')",
                                   (code, now())).lastrowid

    def finish_run(self, run_id: int, status: str, summary: dict) -> None:
        with self.db:
            self.db.execute("update refresh_runs set finished_at=?, status=?, summary=? where id=?",
                            (now(), status, json.dumps(summary, ensure_ascii=False), run_id))
