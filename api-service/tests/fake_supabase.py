"""Supabase simulado en memoria (Auth + PostgREST + RPC) para las pruebas.

Imita lo que importa del comportamiento real:
- RLS de lectura: solo miembros del club ven canchas/tarifas/política.
- RLS de escritura: INSERT de un no-admin da 42501; UPDATE/DELETE de un no-admin
  NO da error, afecta 0 filas (el caso peligroso).
- Restricciones: unique(club_id, name) -> 23505; FK court->rate -> 23503.
- RPC cancel_booking: P0002 si no existe, 42501 si no es dueño ni admin.
"""

import json
import re
import uuid

import httpx

CLUB_A = "11111111-1111-4111-8111-111111111111"
CLUB_B = "22222222-2222-4222-8222-222222222222"
ADMIN_ID = "aaaaaaaa-0000-4000-8000-000000000001"
STUDENT_ID = "bbbbbbbb-0000-4000-8000-000000000002"
ADMIN_TOKEN = "token-admin"
STUDENT_TOKEN = "token-alumno"


def uid() -> str:
    return str(uuid.uuid4())


class FakeSupabase:
    def __init__(self):
        self.users = {
            ADMIN_TOKEN: {"id": ADMIN_ID, "role": "admin", "clubs": {CLUB_A, CLUB_B}},
            STUDENT_TOKEN: {"id": STUDENT_ID, "role": "student", "clubs": {CLUB_A}},
        }
        self.tables: dict[str, list[dict]] = {
            "court": [], "rate": [], "booking": [], "booking_policy": [], "club": [],
        }
        self.lessons: list[dict] = []
        self.calls: list[tuple[str, str]] = []  # (método, ruta)
        self.down = False
        self.explode = False
        self.tables["club"] = [
            {"id": CLUB_A, "timezone": "America/Bogota"},
            {"id": CLUB_B, "timezone": "America/Bogota"},
        ]
        self.tables["booking_policy"] = [
            {"club_id": CLUB_A, "cancellation_hours": 24, "self_cancel_allowed": True},
        ]

    # ------------------------------------------------------------- utilidades
    def add_court(self, club=CLUB_A, name="Cancha 1", **kw) -> dict:
        row = {"id": uid(), "club_id": club, "name": name, "surface": "clay", "active": True,
               "covered": False, "has_lighting": False, "notes": None, **kw}
        self.tables["court"].append(row)
        return row

    def add_rate(self, club=CLUB_A, **kw) -> dict:
        row = {"id": uid(), "club_id": club, "court_id": None, "name": "Tarifa base",
               "category": None, "service": None, "surface": None, "start_time": "08:00:00",
               "end_time": "12:00:00", "weekdays": [1, 2, 3], "price_amount": 30000,
               "active": True, **kw}
        self.tables["rate"].append(row)
        return row

    def add_booking(self, club=CLUB_A, person=STUDENT_ID, **kw) -> dict:
        row = {"id": uid(), "club_id": club, "person_id": person, "status": "confirmed",
               "type": "singles", "starts_at": "2026-12-31T15:00:00+00:00",
               "ends_at": "2026-12-31T16:00:00+00:00", "payment_status": "unpaid",
               "payment_rejection_note": None, "court": {"name": "Cancha 1"}, **kw}
        self.tables["booking"].append(row)
        return row

    def rpc_calls(self, name: str) -> list:
        return [c for c in self.calls if c == ("POST", f"/rest/v1/rpc/{name}")]

    # --------------------------------------------------------------- transporte
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    @staticmethod
    def _err(status, code, message="falla simulada"):
        return httpx.Response(status, json={"code": code, "message": message, "details": None, "hint": None})

    def _handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectTimeout("simulado", request=request)
        if self.explode:
            return httpx.Response(500, json={"code": "XX000", "message": "secreto interno: pg_hba"})

        path = request.url.path
        self.calls.append((request.method, path))
        # Toda llamada debe llevar la publishable key y el token del usuario.
        assert request.headers.get("apikey") == "sb_publishable_test"
        token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        user = self.users.get(token)

        if path == "/auth/v1/user":
            if not user:
                return httpx.Response(401, json={"msg": "invalid JWT"})
            return httpx.Response(200, json={"id": user["id"]})
        if not user:
            return self._err(401, "PGRST301", "JWT invalid")

        if path.startswith("/rest/v1/rpc/"):
            return self._rpc(path.rsplit("/", 1)[1], user, json.loads(request.content or b"{}"))
        return self._rest(request, path.rsplit("/", 1)[1], user)

    # ---------------------------------------------------------------- PostgREST
    def _visible(self, table: str, row: dict, user: dict) -> bool:
        if table == "booking":
            return row["club_id"] in user["clubs"] and (row.get("person_id") == user["id"] or user["role"] == "admin")
        if table == "club":
            return row["id"] in user["clubs"]
        return row["club_id"] in user["clubs"]

    @staticmethod
    def _filters(request: httpx.Request):
        for key, value in request.url.params.multi_items():
            if key in {"select", "order", "limit"}:
                continue
            yield key, value

    def _match(self, row: dict, filters) -> bool:
        for key, value in filters:
            if value.startswith("eq."):
                if str(row.get(key)) != value[3:]:
                    return False
            elif value.startswith("in.("):
                if str(row.get(key)) not in value[4:-1].split(","):
                    return False
        return True

    def _rest(self, request, table, user):
        rows = self.tables[table]
        method = request.method
        filters = list(self._filters(request))
        is_admin = user["role"] == "admin"

        if method == "GET":
            out = [r for r in rows if self._visible(table, r, user) and self._match(r, filters)]
            return httpx.Response(200, json=out)

        body = json.loads(request.content) if request.content else {}

        if method == "POST":
            if not (is_admin and body["club_id"] in user["clubs"]):
                return self._err(403, "42501", "new row violates row-level security policy")
            if table == "court" and any(r["club_id"] == body["club_id"] and r["name"] == body["name"] for r in rows):
                return self._err(409, "23505", "duplicate key")
            if table == "rate" and body.get("court_id") and not any(
                c["id"] == body["court_id"] and c["club_id"] == body["club_id"] for c in self.tables["court"]
            ):
                return self._err(409, "23503", "violates foreign key")
            row = {"id": uid(), **body}
            rows.append(row)
            return httpx.Response(201, json=[row])

        targets = [r for r in rows if self._visible(table, r, user) and self._match(r, filters)]
        if not is_admin:
            return httpx.Response(200, json=[])  # RLS: 0 filas afectadas, sin error

        if method == "PATCH":
            for r in targets:
                if "name" in body and table == "court" and any(
                    o is not r and o["club_id"] == r["club_id"] and o["name"] == body["name"] for o in rows
                ):
                    return self._err(409, "23505", "duplicate key")
                r.update(body)
            return httpx.Response(200, json=targets)

        if method == "DELETE":
            if table == "court" and any(t["id"] == rt["court_id"] for t in targets for rt in self.tables["rate"]):
                return self._err(409, "23503", "violates foreign key")
            for r in targets:
                rows.remove(r)
            return httpx.Response(200, json=targets)

        return self._err(405, "PGRST000")

    # ---------------------------------------------------------------------- RPC
    def _rpc(self, name, user, args):
        if name == "list_my_lessons":
            return httpx.Response(200, json=[
                l for l in self.lessons if l["club_id"] == args["p_club"] and l["club_id"] in user["clubs"]
            ])
        if name == "cancel_booking":
            booking = next((b for b in self.tables["booking"] if b["id"] == args["p_id"]), None)
            if not booking:
                return self._err(404, "P0002", "Booking not found")
            if not (user["role"] == "admin" or booking["person_id"] == user["id"]):
                return self._err(403, "42501", "You cannot cancel this booking")
            booking["status"] = "cancelled"
            return httpx.Response(204)
        return self._err(404, "PGRST202")
