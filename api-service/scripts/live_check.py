#!/usr/bin/env python3
"""Verificación de la API contra el Supabase REAL (separada de pytest).

Uso (desde api-service/):
    .venv/bin/python scripts/live_check.py

Lee, sin imprimirlos nunca:
  - api-service/.env.test.local  -> TEST_ADMIN_EMAIL, TEST_STUDENT_EMAIL, TEST_PASSWORD
  - SUPABASE_URL / SUPABASE_PUBLISHABLE_KEY del entorno, o de api-service/.env,
    o NEXT_PUBLIC_SUPABASE_* de ../.env.local
Variables opcionales: API_BASE_URL (si no, levanta uvicorn en un puerto libre),
LIVE_CLUB_ID (si no, usa un club donde TEST_ADMIN sea admin y TEST_STUDENT alumno).

Crea solo datos con prefijo TEST-API y los borra al final (también si algo
falla, y limpia restos de corridas previas). Las reservas no se pueden borrar
por diseño: quedan canceladas. Sale con código 1 si algún caso falla.
"""

import os
import socket
import subprocess
import sys
import time
import traceback
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "TEST-API"
RESULTS: list[tuple[str, str, str, str, bool]] = []  # id, caso, esperado, obtenido, ok


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def config() -> dict[str, str]:
    test = load_env_file(ROOT / ".env.test.local")
    app_env = load_env_file(ROOT / ".env")
    web_env = load_env_file(ROOT.parent / ".env.local")
    url = os.environ.get("SUPABASE_URL") or app_env.get("SUPABASE_URL") or web_env.get("NEXT_PUBLIC_SUPABASE_URL")
    key = (
        os.environ.get("SUPABASE_PUBLISHABLE_KEY")
        or app_env.get("SUPABASE_PUBLISHABLE_KEY")
        or web_env.get("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY")
    )
    cfg = {
        "url": (url or "").rstrip("/"),
        "key": key or "",
        "admin": os.environ.get("TEST_ADMIN_EMAIL") or test.get("TEST_ADMIN_EMAIL", ""),
        "student": os.environ.get("TEST_STUDENT_EMAIL") or test.get("TEST_STUDENT_EMAIL", ""),
        "password": os.environ.get("TEST_PASSWORD") or test.get("TEST_PASSWORD", ""),
    }
    missing = [k for k, v in cfg.items() if not v]
    if missing:
        sys.exit(f"Falta configuración: {', '.join(missing)}")
    return cfg


def record(cid: str, case: str, expected, obtained, ok: bool | None = None, note: str = "") -> bool:
    ok = (expected == obtained) if ok is None else ok
    RESULTS.append((cid, case, str(expected), f"{obtained}{(' — ' + note) if note else ''}", ok))
    return ok


def expect(cid: str, case: str, resp: httpx.Response, status: int, error_code: str | None = None, check=None):
    note = ""
    ok = resp.status_code == status
    if ok and error_code is not None:
        got = resp.json().get("error", {}).get("code")
        ok = got == error_code
        note = f"error.code={got}"
    if ok and check is not None:
        ok = bool(check(resp))
        note = (note + " " if note else "") + ("" if ok else "falló la verificación del cuerpo")
    expected = f"{status}" + (f" {error_code}" if error_code else "")
    obtained = f"{resp.status_code}" + (f" {note}" if note and not ok else "")
    if not ok and resp.status_code >= 400 and not note:
        try:
            obtained += f" {resp.json().get('error', {}).get('code', '')}"
        except ValueError:
            pass
    record(cid, case, expected, obtained, ok)
    return resp


class Live:
    def __init__(self, cfg: dict[str, str], api: str):
        self.cfg = cfg
        self.api = httpx.Client(base_url=api, timeout=30)
        self.sb = httpx.Client(base_url=cfg["url"], timeout=30)

    def login(self, email: str) -> tuple[dict[str, str], str]:
        r = self.sb.post(
            "/auth/v1/token",
            params={"grant_type": "password"},
            headers={"apikey": self.cfg["key"]},
            json={"email": email, "password": self.cfg["password"]},
        )
        if r.status_code != 200:
            sys.exit(f"Login falló para un usuario de prueba (HTTP {r.status_code}).")
        data = r.json()
        return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]["id"]

    def rest(self, method: str, path: str, headers: dict, **kw) -> httpx.Response:
        return self.sb.request(method, f"/rest/v1/{path}", headers={**headers, "apikey": self.cfg["key"]}, **kw)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(cfg: dict[str, str]):
    port = free_port()
    env = {**os.environ, "SUPABASE_URL": cfg["url"], "SUPABASE_PUBLISHABLE_KEY": cfg["key"]}
    env.pop("SUPABASE_SECRET_KEY", None)
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                return proc, base
        except httpx.HTTPError:
            time.sleep(0.2)
    proc.terminate()
    sys.exit("No arrancó el servidor de la API.")


def discover_club(lv: Live, admin_h, admin_id, student_h, student_id) -> str:
    if os.environ.get("LIVE_CLUB_ID"):
        return os.environ["LIVE_CLUB_ID"]
    def clubs(h, uid, role):
        r = lv.rest("GET", "membership", h, params={"select": "club_id,roles,active", "person_id": f"eq.{uid}", "active": "eq.true"})
        return {m["club_id"] for m in r.json() if role in m["roles"]}
    common = clubs(lv_h := admin_h, admin_id, "admin") & clubs(student_h, student_id, "student")
    if not common:
        sys.exit("No hay un club donde el admin de prueba sea admin y el alumno sea alumno.")
    return sorted(common)[0]


def cleanup(lv: Live, admin_h, club: str):
    """Borra tarifas y luego canchas TEST-API (la FK obliga a ese orden)."""
    base = f"/api/v1/clubs/{club}"
    for kind in ("rates", "courts"):
        rows = lv.api.get(f"{base}/{kind}", headers=admin_h).json()
        for row in rows if isinstance(rows, list) else []:
            if row["name"].startswith(PREFIX):
                lv.api.delete(f"{base}/{kind}/{row['id']}", headers=admin_h)
    left = [
        r["name"] for kind in ("rates", "courts")
        for r in lv.api.get(f"{base}/{kind}", headers=admin_h).json() if r["name"].startswith(PREFIX)
    ]
    record("Z1", "Limpieza: no quedan canchas ni tarifas TEST-API", "0 restos", f"{len(left)} restos", not left)


def run(lv: Live, club: str, admin_h, student_h, student_id, coach_id, booking_ids: list[str]):
    # El módulo `lessons` puede estar apagado en el club: RLS no deja al alumno pedir una
    # clase, pero sí a un admin crearla a su nombre (sin tocar la configuración del club).
    base = f"/api/v1/clubs/{club}"
    tag = uuid.uuid4().hex[:6]
    cname = f"{PREFIX}-{tag}"

    # ------------------------------------------------------------ sin sesión
    expect("G1", "GET /health sin token", lv.api.get("/health"), 200)
    expect("G2", "Listar canchas sin token", lv.api.get(f"{base}/courts"), 401, "unauthorized")
    expect("G3", "Listar canchas con token falso (Auth real)", lv.api.get(f"{base}/courts", headers={"Authorization": "Bearer abc.def.ghi"}), 401, "unauthorized")

    # ----------------------------------------------------------------- admin
    r = expect("A1", "Admin crea cancha", lv.api.post(f"{base}/courts", headers=admin_h, json={"name": cname, "surface": "clay", "covered": True}), 201,
               check=lambda x: x.json()["club_id"] == club and x.json()["covered"] is True)
    court = r.json() if r.status_code == 201 else {"id": str(uuid.uuid4())}
    cid = court["id"]
    expect("A2", "Admin lee cancha por id", lv.api.get(f"{base}/courts/{cid}", headers=admin_h), 200, check=lambda x: x.json()["name"] == cname)
    expect("A3", "Admin lista canchas (incluye la creada)", lv.api.get(f"{base}/courts", headers=admin_h), 200,
           check=lambda x: any(c["id"] == cid for c in x.json()))
    expect("A4", "Admin PATCH parcial de cancha", lv.api.patch(f"{base}/courts/{cid}", headers=admin_h, json={"has_lighting": True}), 200,
           check=lambda x: x.json()["has_lighting"] is True and x.json()["name"] == cname)
    expect("A5", "Cancha duplicada (mismo nombre en el club)", lv.api.post(f"{base}/courts", headers=admin_h, json={"name": cname, "surface": "hard"}), 409, "conflict")
    expect("A6", "PATCH de cancha inexistente", lv.api.patch(f"{base}/courts/{uuid.uuid4()}", headers=admin_h, json={"notes": "x"}), 404, "not_found")
    expect("A7", "Cancha con nombre vacío y superficie inválida", lv.api.post(f"{base}/courts", headers=admin_h, json={"name": " ", "surface": "madera"}), 400, "validation_error")

    rate_body = {"name": f"{PREFIX}-tarifa-{tag}", "court_id": cid, "start_time": "08:00", "end_time": "12:00", "weekdays": [3, 1], "price_amount": 25000}
    r = expect("A8", "Admin crea tarifa asignada a la cancha", lv.api.post(f"{base}/rates", headers=admin_h, json=rate_body), 201,
               check=lambda x: x.json()["weekdays"] == [1, 3] and x.json()["court_id"] == cid)
    rate_id = r.json()["id"] if r.status_code == 201 else str(uuid.uuid4())
    expect("A9", "Admin lee tarifa por id", lv.api.get(f"{base}/rates/{rate_id}", headers=admin_h), 200)
    expect("A10", "Admin PATCH parcial de tarifa", lv.api.patch(f"{base}/rates/{rate_id}", headers=admin_h, json={"price_amount": 27000}), 200,
           check=lambda x: x.json()["price_amount"] == 27000)
    expect("A11", "PATCH tarifa: surface sobre una con court_id (resultado final inválido)", lv.api.patch(f"{base}/rates/{rate_id}", headers=admin_h, json={"surface": "clay"}), 400, "validation_error")
    expect("A12", "Tarifa con cancha inexistente", lv.api.post(f"{base}/rates", headers=admin_h, json={**rate_body, "name": f"{PREFIX}-huérfana-{tag}", "court_id": str(uuid.uuid4())}), 400, "validation_error")
    expect("A13", "Tarifa con horas invertidas", lv.api.post(f"{base}/rates", headers=admin_h, json={**rate_body, "start_time": "12:00", "end_time": "08:00"}), 400, "validation_error")
    expect("A14", "Borrar cancha que tiene tarifa asociada", lv.api.delete(f"{base}/courts/{cid}", headers=admin_h), 409, "conflict")

    # ---------------------------------------------------------------- alumno
    expect("S1", "Alumno lista canchas", lv.api.get(f"{base}/courts", headers=student_h), 200, check=lambda x: any(c["id"] == cid for c in x.json()))
    expect("S2", "Alumno crea cancha", lv.api.post(f"{base}/courts", headers=student_h, json={"name": f"{PREFIX}-alumno-{tag}", "surface": "hard"}), 403, "forbidden")
    expect("S3", "Alumno edita cancha existente (RLS: 0 filas)", lv.api.patch(f"{base}/courts/{cid}", headers=student_h, json={"name": f"{PREFIX}-hackeada"}), 403, "forbidden")
    expect("S4", "Alumno borra cancha existente (RLS: 0 filas)", lv.api.delete(f"{base}/courts/{cid}", headers=student_h), 403, "forbidden")
    expect("S5", "La cancha sigue intacta tras los intentos del alumno", lv.api.get(f"{base}/courts/{cid}", headers=admin_h), 200,
           check=lambda x: x.json()["name"] == cname)
    expect("S6", "Alumno edita tarifa (RLS: 0 filas)", lv.api.patch(f"{base}/rates/{rate_id}", headers=student_h, json={"price_amount": 1}), 403, "forbidden")
    expect("S7", "Alumno borra tarifa (RLS: 0 filas)", lv.api.delete(f"{base}/rates/{rate_id}", headers=student_h), 403, "forbidden")
    expect("S8", "La tarifa sigue intacta", lv.api.get(f"{base}/rates/{rate_id}", headers=admin_h), 200, check=lambda x: x.json()["price_amount"] == 27000)

    # ------------------------------------------------- reservas (alumno)
    r = expect("B1", "GET /bookings/me (estado inicial)", lv.api.get(f"{base}/bookings/me", headers=student_h), 200,
               check=lambda x: "items" in x.json() and "timezone" in x.json() and "policy" in x.json())
    court_rows = [c for c in lv.api.get(f"{base}/courts", headers=student_h).json() if not c["name"].startswith(PREFIX) and c["active"]]
    if not court_rows:
        record("B2", "Crear reserva de prueba", "cancha existente", "no hay cancha activa no-TEST", False)
        return
    start = (datetime.now(timezone.utc) + timedelta(days=400)).replace(hour=3, minute=0, second=0, microsecond=0)
    mine: dict[str, str] = {}
    for kind, hours, extra in (("court", 0, {"type": "singles", "status": "confirmed"}),
                               ("lesson", 3, {"type": "lesson", "status": "confirmed", "coach_id": coach_id})):
        if kind == "lesson" and not coach_id:
            record("B3", "Reserva de clase de prueba", "se crea", "SIN VERIFICAR: el club no tiene entrenador", True, "omitido")
            continue
        s = start + timedelta(hours=hours)
        row = {"club_id": club, "court_id": court_rows[0]["id"], "person_id": student_id,
               "starts_at": s.isoformat(), "ends_at": (s + timedelta(hours=1)).isoformat(), **extra}
        creator = student_h if kind == "court" else admin_h
        ins = lv.sb.post("/rest/v1/booking", headers={**creator, "apikey": lv.cfg["key"], "Prefer": "return=representation"}, json=row)
        ok = ins.status_code == 201
        record("B2" if kind == "court" else "B3", f"Preparación: {'alumno crea' if kind == 'court' else 'admin crea a nombre del alumno'} reserva de {kind} (directo en Supabase)", 201,
               ins.status_code if ok else f"{ins.status_code} {ins.json().get('code', '')}", ok)
        if ok:
            mine[kind] = ins.json()[0]["id"]
            booking_ids.append(mine[kind])

    r = lv.api.get(f"{base}/bookings/me", headers=student_h)
    items = r.json().get("items", []) if r.status_code == 200 else []
    for kind, bid in mine.items():
        found = next((i for i in items if i["id"] == bid), None)
        record(f"B4-{kind}", f"/bookings/me incluye la reserva de {kind}", f"kind={kind}", found["kind"] if found else "no aparece",
               bool(found) and found["kind"] == kind and (found["court_name"] or "") != "" and found["status"] in {"confirmed", "pending"})
    body = r.json() if r.status_code == 200 else {}
    record("B5", "/bookings/me trae policy y timezone", "policy{cancellation_hours,self_cancel_allowed} + timezone",
           f"policy={'sí' if body.get('policy') else 'no'}, timezone={body.get('timezone')}",
           bool(body.get("policy")) and "self_cancel_allowed" in body["policy"] and bool(body.get("timezone")))

    any_bid = next(iter(mine.values()), str(uuid.uuid4()))
    expect("B6", "Cancelar una reserva con club_id de otro club (URL)", lv.api.post(f"/api/v1/clubs/{uuid.uuid4()}/bookings/{any_bid}/cancel", headers=student_h), 404, "not_found")
    expect("B7", "Cancelar una reserva inexistente", lv.api.post(f"{base}/bookings/{uuid.uuid4()}/cancel", headers=student_h), 404, "not_found")
    expect("B8", "Cancelar sin token", lv.api.post(f"{base}/bookings/{any_bid}/cancel"), 401, "unauthorized")
    for kind, bid in mine.items():
        expect(f"B9-{kind}", f"Alumno cancela su reserva de {kind}", lv.api.post(f"{base}/bookings/{bid}/cancel", headers=student_h), 200,
               check=lambda x: x.json()["status"] == "cancelled")
    items = lv.api.get(f"{base}/bookings/me", headers=student_h).json().get("items", [])
    for kind, bid in mine.items():
        found = next((i for i in items if i["id"] == bid), None)
        record(f"B10-{kind}", f"/bookings/me muestra la {kind} como cancelada", "cancelled", found["status"] if found else "no aparece",
               bool(found) and found["status"] == "cancelled")


def main() -> int:
    cfg = config()
    proc = None
    api = os.environ.get("API_BASE_URL")
    if not api:
        proc, api = start_server(cfg)
    lv = Live(cfg, api)
    booking_ids: list[str] = []
    club = None
    admin_h = None
    try:
        admin_h, admin_id = lv.login(cfg["admin"])
        student_h, student_id = lv.login(cfg["student"])
        club = discover_club(lv, admin_h, admin_id, student_h, student_id)
        coaches = lv.rest("GET", "membership", admin_h, params={"select": "person_id,roles", "club_id": f"eq.{club}", "active": "eq.true"}).json()
        coach_id = next((m["person_id"] for m in coaches if "coach" in m["roles"]), None)
        cleanup(lv, admin_h, club)  # restos de corridas anteriores
        RESULTS.clear()
        run(lv, club, admin_h, student_h, student_id, coach_id, booking_ids)
    except Exception as exc:  # una excepción no debe saltarse la limpieza
        for fr in traceback.extract_tb(exc.__traceback__):  # solo líneas del script; sin cuerpos
            if fr.filename == __file__:
                print(f"  excepción en línea {fr.lineno}: {fr.line}", file=sys.stderr)
        record("X", "Ejecución del script", "sin excepciones", f"{type(exc).__name__}", False)
    finally:
        if club and admin_h:
            try:
                cleanup(lv, admin_h, club)
            except Exception as exc:
                record("Z1", "Limpieza", "ok", type(exc).__name__, False)
        if proc:
            proc.terminate()

    print(f"\n| ID | Caso | Esperado | Obtenido | Resultado |\n|---|---|---|---|---|")
    for cid, case, exp, got, ok in RESULTS:
        print(f"| {cid} | {case} | {exp} | {got} | {'OK' if ok else 'FALLA'} |")
    failed = [r for r in RESULTS if not r[4]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} casos OK. Reservas creadas (quedan canceladas): {len(booking_ids)}.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
