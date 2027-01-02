"""LEDit Radar 2.0 private local service (contacts intelligence and management).

python radar_v2/services/radar_service.py          -> http://127.0.0.1:5176  (loopback only)

Security model
  * binds to 127.0.0.1 only; Host header must be 127.0.0.1:<port> / localhost:<port> (DNS-rebinding guard)
  * every /api request needs the X-Radar-Token header; the token is random per install and lives in
    %LOCALAPPDATA%\\LEDitRadar\\radar_v2\\service.token (the Vite dev proxy adds it; the browser never sees it)
  * a request carrying an Origin header must come from the local LEDit Radar frontend
  * POST bodies must be JSON (application/json) and at most 64 KB; every field is validated
  * a fixed allow-list of endpoints; no file paths, SQL, shell or code are accepted from the client
  * the municipalities database is only read (mode=ro); all edits go to the radar_v2 overlay database
"""
from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).parent))
import contact_model  # noqa: E402
import intel  # noqa: E402
import workbook  # noqa: E402
from overlay import COMMERCIAL, ROLE_KEYS, Overlay  # noqa: E402

PORT = int(os.environ.get("LEDIT_RADAR_SERVICE_PORT", "5176"))
ALLOWED_ORIGINS = {"http://127.0.0.1:5174", "http://localhost:5174", "http://127.0.0.1:5175", "http://localhost:5175"}
REPO = Path(__file__).resolve().parents[2]
MAX_BODY = 64 * 1024
CODE_RX = re.compile(r"^\d{3,5}$")
KEY_RX = re.compile(r"^(e:[^\s@]{1,64}@[a-z0-9.-]{1,190}|p:\+?\d{5,16}|m:[0-9a-f]{12}|id:\d{1,9})$")
ACTIONS = {"confirm", "correct", "reject", "outdated", "reset", "dnc", "approve", "role"}


def state_dir() -> Path:
    d = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LEDitRadar" / "radar_v2"
    d.mkdir(parents=True, exist_ok=True)
    return d


def token_path() -> Path:
    return state_dir() / "service.token"


def load_token() -> str:
    p = token_path()
    if p.exists() and len(p.read_text().strip()) >= 32:
        return p.read_text().strip()
    t = secrets.token_urlsafe(32)
    p.write_text(t)
    return t


def venv_python() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LEDitRadar" / "venv-municipalities" / "Scripts" / "python.exe"


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class Radar:
    """Application state shared by the request threads."""

    def __init__(self, overlay: Overlay | None = None, db_path: Path | None = None):
        self.ov = overlay or Overlay()
        self.db_path = db_path or contact_model.municipalities_db()
        self.lock = threading.RLock()
        self.refresh_lock = threading.Lock()      # one ΚΗΜΔΗΣ worker at a time (3 s spacing is per process)
        self.refresh: dict = {"running": False}
        self._cache: tuple[float, float, dict] | None = None

    # ------------------------------------------------------------ model
    def model(self) -> dict:
        with self.lock:
            mtime = max(self.db_path.stat().st_mtime, Path(str(self.db_path) + "-wal").stat().st_mtime
                        if Path(str(self.db_path) + "-wal").exists() else 0)
            ov_mtime = self.ov.path.stat().st_mtime + (Path(str(self.ov.path) + "-wal").stat().st_mtime
                                                       if Path(str(self.ov.path) + "-wal").exists() else 0)
            if self._cache and self._cache[0] == mtime and self._cache[1] == ov_mtime:
                return self._cache[2]
            m = contact_model.build(intel.load_base(self.db_path), self.ov)
            self._cache = (mtime, ov_mtime, m)
            return m

    def invalidate(self):
        with self.lock:
            self._cache = None

    def muni(self, code: str) -> dict:
        if not CODE_RX.match(code or ""):
            raise ApiError(400, "Μη έγκυρος κωδικός δήμου")
        m = next((m for m in self.model()["municipalities"] if m["official_code"] == code), None)
        if not m:
            raise ApiError(404, "Ο δήμος δεν βρέθηκε")
        return m

    def contact_exists(self, code: str, key: str) -> dict:
        if not KEY_RX.match(key or ""):
            raise ApiError(400, "Μη έγκυρο κλειδί επαφής")
        c = next((c for c in self.model()["contacts"] if c["official_code"] == code and c["key"] == key), None)
        if not c:
            raise ApiError(404, "Η επαφή δεν βρέθηκε")
        return c

    # ------------------------------------------------------------ refresh one municipality
    def start_refresh(self, code: str, refs: list[str]) -> dict:
        m = self.muni(code)
        if not m["searched"]:
            raise ApiError(409, "Ο δήμος δεν ανήκει στο πιλοτικό· η πανελλαδική αναζήτηση δεν έχει εγκριθεί.")
        hold = state_dir() / "refresh.hold"
        if hold.exists():
            raise ApiError(409, "Οι ανανεώσεις είναι σε αναμονή: η μηχανή δήμων εκτελεί εργασία με κλήσεις ΚΗΜΔΗΣ. "
                                + (hold.read_text(encoding="utf-8").strip()[:200] or ""))
        if any(r["status"] == "RUNNING" for r in m["discovery_runs"]) or self._discovery_running():
            raise ApiError(409, "Η μηχανή ανακάλυψης δήμων τρέχει ήδη· δοκιμάστε όταν τελειώσει.")
        if not venv_python().exists():
            raise ApiError(503, "Δεν βρέθηκε το περιβάλλον Python της μηχανής δήμων (venv-municipalities).")
        if not self.refresh_lock.acquire(blocking=False):
            raise ApiError(409, "Τρέχει ήδη ανανέωση άλλου δήμου.")
        run_id = self.ov.start_run(code)
        self.refresh = {"running": True, "official_code": code, "municipality": m["name_el"], "run_id": run_id,
                        "started_at": time.time(), "stage": "Ανάγνωση εγγράφων ΚΗΜΔΗΣ"}
        threading.Thread(target=self._refresh_worker, args=(code, refs, run_id), daemon=True).start()
        return self.refresh

    def _discovery_running(self) -> bool:
        db = intel.connect_ro(self.db_path)
        try:
            return db.execute("select count(*) from discovery_runs where status='RUNNING'").fetchone()[0] > 0
        finally:
            db.close()

    def _refresh_worker(self, code: str, refs: list[str], run_id: int):
        summary: dict = {}
        status = "COMPLETED"
        try:
            cmd = [str(venv_python()), str(Path(__file__).with_name("procurement_contacts.py")), code]
            for r in refs:
                cmd += ["--ref", r]
            p = subprocess.run(cmd, cwd=REPO, capture_output=True, timeout=900, encoding="utf-8",
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if p.returncode != 0:
                raise RuntimeError((p.stderr or p.stdout or "άγνωστο σφάλμα").strip().splitlines()[-1][:300])
            res = json.loads(p.stdout)
            known = {c["key"] for c in self.model()["contacts"] if c["official_code"] == code}
            kept, seen = [], set()
            for h in res["kept"]:
                ck = "e:" + h["email"].lower() if h.get("email") else "p:" + (intel.norm_phone(h.get("phone")) or "")
                if (ck, h["reference"]) in seen:
                    continue
                seen.add((ck, h["reference"]))
                kept.append({**h, "ckey": ck, "evidence": h.get("evidence"), "known": ck in known})
            self.ov.store_candidates(code, kept, res["rejected"])
            summary = {"documents": len(res["documents"]), "kept": len(kept), "new": sum(not k["known"] for k in kept),
                       "rejected": len(res["rejected"]), "errors": res["errors"], "skipped": res["skipped"]}
            if res["errors"]:
                status = "PARTIAL"
        except Exception as e:  # noqa: BLE001 - reported to the user
            status, summary = "FAILED", {"error": str(e)[:300]}
        finally:
            self.ov.finish_run(run_id, status, summary)
            self.invalidate()
            self.refresh = {"running": False, "official_code": code, "run_id": run_id, "status": status, "summary": summary,
                            "finished_at": time.time()}
            self.refresh_lock.release()

    def decide_candidate(self, code: str, key: str, reference: str, decision: str) -> None:
        if decision not in ("ACCEPTED", "DISMISSED"):
            raise ApiError(400, "Μη έγκυρη απόφαση")
        row = self.ov.db.execute("select * from doc_candidates where official_code=? and ckey=? and reference=?",
                                 (code, key, reference)).fetchone()
        if not row:
            raise ApiError(404, "Το εύρημα δεν βρέθηκε")
        if decision == "ACCEPTED":
            known = any(c["key"] == key for c in self.model()["contacts"] if c["official_code"] == code)
            role = intel.FROM_TYPE.get(row["department_type"] or "", "OTHER")
            if not known:
                self.ov.add_contact(code, {"email": row["email"], "phone": row["phone"], "role": role,
                                           "department_label": intel.ROLE[role]["label"], "source_url": row["source_url"]})
            else:
                self.ov.contact_action(code, key, "confirm")
        with self.ov.db:
            self.ov.db.execute("update doc_candidates set decision=? where official_code=? and ckey=? and reference=?",
                               (decision, code, key, reference))
            self.ov._log(code, key, "document_candidate", None, {"reference": reference, "decision": decision})


# ------------------------------------------------------------------ HTTP layer

def _s(v, n=300):
    if v is None:
        return None
    if not isinstance(v, (str, int, float)):
        raise ApiError(400, "Μη έγκυρη τιμή")
    v = str(v).strip()
    if len(v) > n:
        raise ApiError(400, "Πολύ μεγάλη τιμή")
    return v or None


def _url(v):
    v = _s(v, 1000)
    if v and not re.match(r"^https?://[^\s<>\"']+$", v):
        raise ApiError(400, "Η πηγή πρέπει να είναι διεύθυνση http(s)")
    return v


def make_handler(radar: Radar, token: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "LEDitRadar/2"
        sys_version = ""

        def log_message(self, fmt, *args):  # quiet; no contact data in logs
            pass

        # ---------------------------------------------------- guards
        def _guard(self):
            host = (self.headers.get("Host") or "").lower()
            if host not in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"):
                raise ApiError(403, "Host not allowed")
            origin = self.headers.get("Origin")
            if origin and origin not in ALLOWED_ORIGINS:
                raise ApiError(403, "Origin not allowed")
            if not secrets.compare_digest(self.headers.get("X-Radar-Token") or "", token):
                raise ApiError(401, "Missing or wrong token")

        def _body(self) -> dict:
            if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
                raise ApiError(415, "JSON required")
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise ApiError(413, "Body too large")
            try:
                d = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                raise ApiError(400, "Invalid JSON") from None
            if not isinstance(d, dict):
                raise ApiError(400, "Invalid JSON")
            return d

        def _send(self, status: int, payload, ctype="application/json; charset=utf-8", extra: dict | None = None):
            data = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False, default=str).encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _run(self, method: str):
            try:
                u = urlparse(self.path)
                if not u.path.startswith("/api/"):
                    raise ApiError(404, "Not found")
                self._guard()
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                body = self._body() if method == "POST" else {}
                route = ROUTES.get((method, u.path))
                if not route:
                    raise ApiError(404, "Not found")
                res = route(self, q, body)
                if isinstance(res, tuple):
                    self._send(200, res[0], res[1], res[2])
                else:
                    self._send(200, res)
            except ApiError as e:
                self._send(e.status, {"error": str(e)})
            except ValueError as e:  # validation errors from the overlay
                self._send(400, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                self._send(500, {"error": f"Εσωτερικό σφάλμα: {type(e).__name__}"})

        def do_GET(self):
            self._run("GET")

        def do_POST(self):
            self._run("POST")

        def do_PUT(self):
            self._send(405, {"error": "Method not allowed"})

        do_DELETE = do_PATCH = do_PUT

        # ---------------------------------------------------- endpoints
        def health(self, q, b):
            m = radar.model()
            return {"ok": True, "service": "ledit-radar-contacts", "version": 1, "database_modified": m["database_modified"],
                    "contacts": len(m["contacts"]), "refresh": radar.refresh}

        def data(self, q, b):
            m = radar.model()
            return {k: m[k] for k in ("municipalities", "contacts", "coverage", "generated_at", "database_modified",
                                      "inactive_contacts")} | {"roles": intel.ROLES, "tiers": intel.TIER_LABEL}

        def history(self, q, b):
            code = q.get("code")
            if code and not CODE_RX.match(code):
                raise ApiError(400, "Μη έγκυρος κωδικός δήμου")
            key = q.get("key")
            if key and not KEY_RX.match(key):
                raise ApiError(400, "Μη έγκυρο κλειδί επαφής")
            return {"history": radar.ov.history(code, key, 300)}

        def contact_action(self, q, b):
            code, key, action = _s(b.get("code")), _s(b.get("key")), _s(b.get("action"))
            radar.muni(code)
            radar.contact_exists(code, key)
            if action not in ACTIONS:
                raise ApiError(400, "Μη έγκυρη ενέργεια")
            payload = b.get("payload") or {}
            if not isinstance(payload, dict):
                raise ApiError(400, "Μη έγκυρα δεδομένα")
            if action == "correct":
                fields = payload.get("fields") or {}
                if not isinstance(fields, dict):
                    raise ApiError(400, "Μη έγκυρα πεδία")
                clean = {k: _s(v, 300) for k, v in fields.items()}
                if clean.get("email") and not re.match(r"^[^\s@]+@[^\s@]+\.[a-z]{2,}$", clean["email"].lower()):
                    raise ApiError(400, "Μη έγκυρο email")
                payload = {"fields": clean, "role": payload.get("role")}
            if action in ("dnc", "approve") and "value" in payload and not isinstance(payload["value"], bool):
                raise ApiError(400, "Μη έγκυρη τιμή")
            res = radar.ov.contact_action(code, key, action, payload)
            radar.invalidate()
            return {"ok": True, "override": res}

        def contact_note(self, q, b):
            code, key = _s(b.get("code")), _s(b.get("key"))
            radar.muni(code)
            if key:
                radar.contact_exists(code, key)
            radar.ov.add_note(code, _s(b.get("body"), 4000), key)
            radar.invalidate()
            return {"ok": True}

        def add_contact(self, q, b):
            code = _s(b.get("code"))
            radar.muni(code)
            role = _s(b.get("role"))
            if role and role not in ROLE_KEYS:
                raise ApiError(400, "Άγνωστο τμήμα")
            ckey = radar.ov.add_contact(code, {"contact_name": _s(b.get("contact_name")), "job_title": _s(b.get("job_title")),
                                               "email": _s(b.get("email")), "phone": _s(b.get("phone"), 40),
                                               "department_label": _s(b.get("department_label")), "role": role,
                                               "source_url": _url(b.get("source_url"))})
            radar.invalidate()
            return {"ok": True, "key": ckey}

        def preferred(self, q, b):
            code, role, key = _s(b.get("code")), _s(b.get("role")), _s(b.get("key"))
            radar.muni(code)
            if key:
                radar.contact_exists(code, key)
            radar.ov.set_preferred(code, role, key)
            radar.invalidate()
            return {"ok": True}

        def status(self, q, b):
            code, st = _s(b.get("code")), _s(b.get("status"))
            radar.muni(code)
            if st not in COMMERCIAL:
                raise ApiError(400, "Άγνωστη εμπορική κατάσταση")
            radar.ov.set_commercial_status(code, st)
            radar.invalidate()
            return {"ok": True}

        def refresh(self, q, b):
            code = _s(b.get("code"))
            refs = b.get("refs") or []
            if not isinstance(refs, list) or len(refs) > 4 or not all(isinstance(r, str) and re.match(r"^\d{2}PROC\d{9}$", r) for r in refs):
                raise ApiError(400, "Μη έγκυρος αριθμός ΚΗΜΔΗΣ")
            return radar.start_refresh(code, refs)

        def refresh_status(self, q, b):
            return radar.refresh

        def candidate(self, q, b):
            code, key, ref, dec = _s(b.get("code")), _s(b.get("key")), _s(b.get("reference"), 40), _s(b.get("decision"))
            radar.muni(code)
            if not KEY_RX.match(key or ""):
                raise ApiError(400, "Μη έγκυρο κλειδί επαφής")
            radar.decide_candidate(code, key, ref or "", dec)
            radar.invalidate()
            return {"ok": True}

        def export(self, q, b):
            codes = b.get("codes")
            if codes is not None and (not isinstance(codes, list) or not all(isinstance(c, str) and CODE_RX.match(c) for c in codes)):
                raise ApiError(400, "Μη έγκυροι κωδικοί")
            model = radar.model()
            name = None
            if codes and len(codes) == 1:
                m = radar.muni(codes[0])
                name = f"LEDit_Radar_{m['official_code']}_{time.strftime('%Y%m%d_%H%M%S')}.xlsx"
            p = workbook.save(model, set(codes) if codes else None, name)
            return (p.read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    {"Content-Disposition": f'attachment; filename="{p.name}"', "X-Saved-To": p.name})

    ROUTES = {
        ("GET", "/api/health"): Handler.health,
        ("GET", "/api/data"): Handler.data,
        ("GET", "/api/history"): Handler.history,
        ("GET", "/api/refresh"): Handler.refresh_status,
        ("POST", "/api/contacts/action"): Handler.contact_action,
        ("POST", "/api/contacts/note"): Handler.contact_note,
        ("POST", "/api/contacts"): Handler.add_contact,
        ("POST", "/api/preferred"): Handler.preferred,
        ("POST", "/api/municipality/status"): Handler.status,
        ("POST", "/api/refresh"): Handler.refresh,
        ("POST", "/api/candidates"): Handler.candidate,
        ("POST", "/api/export"): Handler.export,
    }
    return Handler


def serve(port: int = PORT, radar: Radar | None = None, token: str | None = None) -> ThreadingHTTPServer:
    radar = radar or Radar()
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(radar, token or load_token()))
    srv.daemon_threads = True
    return srv


def main():
    srv = serve()
    print(f"LEDit Radar contacts service on http://127.0.0.1:{srv.server_port} (token in {token_path()})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
