import httpx

from .fake_supabase import ADMIN_ID, CLUB_A, CLUB_B, STUDENT_ID, uid

COURTS = f"/api/v1/clubs/{CLUB_A}/courts"
RATES = f"/api/v1/clubs/{CLUB_A}/rates"
BOOKINGS = f"/api/v1/clubs/{CLUB_A}/bookings"
NEW_COURT = {"name": "Cancha Central", "surface": "hard", "covered": True}
NEW_RATE = {
    "name": "Mañanas", "start_time": "08:00", "end_time": "12:00",
    "weekdays": [3, 1, 1], "price_amount": 25000,
}


def assert_error(resp, status, code):
    assert resp.status_code == status, resp.text
    body = resp.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str)


# ------------------------------------------------------------------ general
def test_health_sin_token(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_swagger_declara_esquema_bearer(client):
    spec = client.get("/openapi.json").json()
    assert spec["components"]["securitySchemes"]["BearerAuth"]["scheme"] == "bearer"
    assert client.get("/docs").status_code == 200


def test_401_sin_token(client):
    r = client.get(COURTS)
    assert_error(r, 401, "unauthorized")
    assert r.headers["www-authenticate"] == "Bearer"


def test_401_token_invalido(client):
    assert_error(client.get(COURTS, headers={"Authorization": "Bearer falso"}), 401, "unauthorized")


def test_503_si_supabase_no_responde_no_es_401(client, fake, admin):
    fake.down = True
    assert_error(client.get(COURTS, headers=admin), 503, "service_unavailable")


def test_500_sin_detalles_internos(client, fake, admin):
    # El token es válido (Auth responde), pero PostgREST falla con un error inesperado.
    fake._rest = lambda *a, **k: httpx.Response(
        500, json={"code": "XX000", "message": "secreto interno: pg_hba"}
    )
    r = client.get(COURTS, headers=admin)
    assert_error(r, 500, "internal_error")
    assert "pg_hba" not in r.text and "XX000" not in r.text


def test_ruta_inexistente_usa_formato_unico(client):
    assert_error(client.get("/api/v1/nada"), 404, "not_found")


# -------------------------------------------------------------------- canchas
def test_listar_canchas_solo_del_club(client, fake, admin):
    fake.add_court(name="B", )
    fake.add_court(name="A")
    fake.add_court(club=CLUB_B, name="Ajena")
    r = client.get(COURTS, headers=admin)
    assert r.status_code == 200
    assert {c["name"] for c in r.json()} == {"A", "B"}


def test_crear_cancha_201(client, fake, admin):
    r = client.post(COURTS, json=NEW_COURT, headers=admin)
    assert r.status_code == 201
    assert r.json()["name"] == "Cancha Central" and r.json()["club_id"] == CLUB_A
    assert fake.tables["court"][0]["club_id"] == CLUB_A


def test_400_cancha_invalida(client, admin):
    r = client.post(COURTS, json={"name": "  ", "surface": "madera"}, headers=admin)
    assert_error(r, 400, "validation_error")
    fields = {d["field"] for d in r.json()["error"]["details"]}
    assert {"name", "surface"} <= fields


def test_400_uuid_invalido_en_ruta(client, admin):
    assert_error(client.get(f"{COURTS}/no-es-uuid", headers=admin), 400, "validation_error")
    assert_error(client.get("/api/v1/clubs/xyz/courts", headers=admin), 400, "validation_error")


def test_400_patch_vacio_y_null_en_campo_obligatorio(client, fake, admin):
    court = fake.add_court()
    assert_error(client.patch(f"{COURTS}/{court['id']}", json={}, headers=admin), 400, "validation_error")
    assert_error(client.patch(f"{COURTS}/{court['id']}", json={"name": None}, headers=admin), 400, "validation_error")


def test_400_json_malformado(client, admin):
    r = client.post(COURTS, content="{no es json", headers={**admin, "Content-Type": "application/json"})
    assert_error(r, 400, "validation_error")


def test_404_cancha_inexistente_y_de_otro_club(client, fake, admin):
    ajena = fake.add_court(club=CLUB_B, name="Ajena")
    assert_error(client.get(f"{COURTS}/{uid()}", headers=admin), 404, "not_found")
    # Existe, pero en otro club: la consulta filtra por club_id de la URL.
    assert_error(client.get(f"{COURTS}/{ajena['id']}", headers=admin), 404, "not_found")
    assert_error(client.delete(f"{COURTS}/{uid()}", headers=admin), 404, "not_found")


def test_409_cancha_duplicada(client, fake, admin):
    fake.add_court(name="Cancha Central")
    assert_error(client.post(COURTS, json=NEW_COURT, headers=admin), 409, "conflict")


def test_403_alumno_no_puede_crear(client, student):
    assert_error(client.post(COURTS, json=NEW_COURT, headers=student), 403, "forbidden")


def test_403_patch_sin_permiso_afecta_0_filas_no_es_exito(client, fake, student):
    court = fake.add_court(name="Original")
    r = client.patch(f"{COURTS}/{court['id']}", json={"name": "Hackeada"}, headers=student)
    assert_error(r, 403, "forbidden")
    assert court["name"] == "Original"


def test_403_delete_sin_permiso_afecta_0_filas_no_es_exito(client, fake, student):
    court = fake.add_court()
    assert_error(client.delete(f"{COURTS}/{court['id']}", headers=student), 403, "forbidden")
    assert fake.tables["court"] == [court]


def test_patch_parcial_y_delete_204(client, fake, admin):
    court = fake.add_court(name="Vieja")
    r = client.patch(f"{COURTS}/{court['id']}", json={"has_lighting": True}, headers=admin)
    assert r.status_code == 200 and r.json()["has_lighting"] is True and r.json()["name"] == "Vieja"
    assert client.delete(f"{COURTS}/{court['id']}", headers=admin).status_code == 204
    assert fake.tables["court"] == []


def test_409_delete_cancha_con_tarifas(client, fake, admin):
    court = fake.add_court()
    fake.add_rate(court_id=court["id"])
    assert_error(client.delete(f"{COURTS}/{court['id']}", headers=admin), 409, "conflict")


# -------------------------------------------------------------------- tarifas
def test_crear_tarifa_normaliza_dias(client, admin):
    r = client.post(RATES, json=NEW_RATE, headers=admin)
    assert r.status_code == 201 and r.json()["weekdays"] == [1, 3]


def test_400_tarifa_horas_precio_y_asignacion(client, fake, admin):
    court = fake.add_court()
    bad = [
        {**NEW_RATE, "start_time": "12:00", "end_time": "08:00"},
        {**NEW_RATE, "start_time": "8:00"},
        {**NEW_RATE, "price_amount": -1},
        {**NEW_RATE, "price_amount": 10.5},
        {**NEW_RATE, "weekdays": []},
        {**NEW_RATE, "court_id": court["id"], "surface": "clay"},
        {**NEW_RATE, "club_id": CLUB_B},
    ]
    for body in bad:
        assert_error(client.post(RATES, json=body, headers=admin), 400, "validation_error")


def test_400_tarifa_con_cancha_de_otro_club_en_post(client, fake, admin):
    ajena = fake.add_court(club=CLUB_B, name="Ajena")
    r = client.post(RATES, json={**NEW_RATE, "court_id": ajena["id"]}, headers=admin)
    assert_error(r, 400, "validation_error")  # 23503 en POST -> 400, no 409


def test_patch_tarifa_valida_el_resultado_final(client, fake, admin):
    court = fake.add_court()
    rate = fake.add_rate(court_id=court["id"])
    # `surface` solo es válido, pero el resultado final tendría court_id Y surface.
    r = client.patch(f"{RATES}/{rate['id']}", json={"surface": "clay"}, headers=admin)
    assert_error(r, 400, "validation_error")
    # Hora de inicio posterior al fin actual (12:00) -> inválido solo en el final.
    r = client.patch(f"{RATES}/{rate['id']}", json={"start_time": "13:00"}, headers=admin)
    assert_error(r, 400, "validation_error")
    # Cambiar de cancha a superficie enviando ambos campos -> válido.
    r = client.patch(f"{RATES}/{rate['id']}", json={"court_id": None, "surface": "clay"}, headers=admin)
    assert r.status_code == 200 and r.json()["court_id"] is None and r.json()["surface"] == "clay"


def test_listar_tarifas_con_service_de_cursos_y_torneos(client, fake, admin):
    # Hallazgo contra el Supabase real: booking_type también tiene 'course' y 'tournament'.
    fake.add_rate(name="Cursos", service="course")
    fake.add_rate(name="Torneos", service="tournament")
    r = client.get(RATES, headers=admin)
    assert r.status_code == 200
    assert {x["service"] for x in r.json()} == {"course", "tournament"}


def test_editar_tarifa_de_curso_conserva_service(client, fake, admin):
    rate = fake.add_rate(service="course")
    # Activar/desactivar: PATCH parcial, no toca service.
    r = client.patch(f"{RATES}/{rate['id']}", json={"active": False}, headers=admin)
    assert r.status_code == 200 and r.json()["service"] == "course" and r.json()["active"] is False
    # Editar enviando el registro completo, con service 'tournament' explícito.
    r = client.patch(
        f"{RATES}/{rate['id']}", json={**NEW_RATE, "service": "tournament", "court_id": None, "surface": None}, headers=admin
    )
    assert r.status_code == 200 and r.json()["service"] == "tournament"
    assert_error(client.patch(f"{RATES}/{rate['id']}", json={"service": "otro"}, headers=admin), 400, "validation_error")


def test_403_alumno_no_puede_editar_ni_borrar_tarifa(client, fake, student):
    rate = fake.add_rate()
    assert_error(client.patch(f"{RATES}/{rate['id']}", json={"price_amount": 1}, headers=student), 403, "forbidden")
    assert_error(client.delete(f"{RATES}/{rate['id']}", headers=student), 403, "forbidden")
    assert rate["price_amount"] == 30000


def test_404_tarifa_inexistente(client, admin):
    assert_error(client.get(f"{RATES}/{uid()}", headers=admin), 404, "not_found")
    assert_error(client.patch(f"{RATES}/{uid()}", json={"price_amount": 1}, headers=admin), 404, "not_found")


# -------------------------------------------------------------------- reservas
def test_mis_reservas_une_canchas_y_clases_con_policy(client, fake, student):
    fake.add_booking(type="doubles")
    fake.add_booking(person="otro-usuario")  # de otra persona: no se ve
    fake.lessons = [
        {"id": uid(), "club_id": CLUB_A, "status": "confirmed", "starts_at": "2026-12-30T10:00:00+00:00",
         "ends_at": "2026-12-30T11:00:00+00:00", "court_name": "Cancha 2", "viewer_role": "student",
         "counterpart_name": "Ana Coach", "notes": None, "payment_status": "unpaid",
         "payment_proof_path": None, "payment_rejection_note": None},
        {"id": uid(), "club_id": CLUB_A, "status": "confirmed", "starts_at": "2026-12-29T10:00:00+00:00",
         "ends_at": "2026-12-29T11:00:00+00:00", "court_name": "Cancha 2", "viewer_role": "coach",
         "counterpart_name": "Alumno X", "notes": None, "payment_status": "unpaid",
         "payment_proof_path": None, "payment_rejection_note": None},
    ]
    r = client.get(f"{BOOKINGS}/me", headers=student)
    assert r.status_code == 200
    body = r.json()
    assert [i["kind"] for i in body["items"]] == ["lesson", "court"]  # ordenadas por fecha
    assert body["items"][0]["counterpart_name"] == "Ana Coach"
    assert body["items"][1]["type"] == "doubles" and body["items"][1]["court_name"] == "Cancha 1"
    assert body["policy"] == {"cancellation_hours": 24, "self_cancel_allowed": True}
    assert body["timezone"] == "America/Bogota"


def test_cancelar_reserva_ok(client, fake, student):
    b = fake.add_booking()
    r = client.post(f"{BOOKINGS}/{b['id']}/cancel", headers=student)
    assert r.status_code == 200 and r.json() == {"id": b["id"], "status": "cancelled"}
    assert b["status"] == "cancelled" and len(fake.rpc_calls("cancel_booking")) == 1


def test_cancelar_reserva_de_otro_club_da_404_y_no_llama_rpc(client, fake, admin):
    # El admin es miembro de A y B, así que ve la reserva de B... pero la URL es de A.
    otra = fake.add_booking(club=CLUB_B, person=ADMIN_ID)
    r = client.post(f"{BOOKINGS}/{otra['id']}/cancel", headers=admin)
    assert_error(r, 404, "not_found")
    assert fake.rpc_calls("cancel_booking") == []
    assert otra["status"] == "confirmed"


def test_cancelar_reserva_invisible_da_404_sin_rpc(client, fake, student):
    ajena = fake.add_booking(person="otro-usuario")  # RLS no se la deja ver al alumno
    assert_error(client.post(f"{BOOKINGS}/{ajena['id']}/cancel", headers=student), 404, "not_found")
    assert fake.rpc_calls("cancel_booking") == []


def test_cancelar_respeta_self_cancel_allowed(client, fake, student):
    fake.tables["booking_policy"][0]["self_cancel_allowed"] = False
    b = fake.add_booking()
    assert_error(client.post(f"{BOOKINGS}/{b['id']}/cancel", headers=student), 403, "forbidden")
    assert fake.rpc_calls("cancel_booking") == [] and b["status"] == "confirmed"


def test_cancelar_requiere_token(client, fake):
    b = fake.add_booking()
    assert_error(client.post(f"{BOOKINGS}/{b['id']}/cancel"), 401, "unauthorized")


# ----------------------------------------------------------------------- CORS
def test_cors_solo_origenes_permitidos(client):
    ok = client.options(
        COURTS,
        headers={"Origin": "https://tennis-clubs-aca.vercel.app",
                 "Access-Control-Request-Method": "POST",
                 "Access-Control-Request-Headers": "authorization,content-type"},
    )
    assert ok.status_code == 200
    assert ok.headers["access-control-allow-origin"] == "https://tennis-clubs-aca.vercel.app"

    bad = client.options(
        COURTS, headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"}
    )
    assert "access-control-allow-origin" not in bad.headers


# ------------------------------------------------------------------ seguridad
def test_la_api_ignora_la_secret_key_aunque_este_en_el_entorno(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_no_debe_cargarse")
    settings = Settings()
    assert not any("secret" in name for name in Settings.model_fields)
    assert "sb_secret_no_debe_cargarse" not in settings.model_dump_json()


def test_500_lleva_cabeceras_cors(client, fake, admin):
    fake._rest = lambda *a, **k: httpx.Response(500, json={"code": "XX000", "message": "x"})
    r = client.get(COURTS, headers={**admin, "Origin": "http://localhost:3000"})
    assert_error(r, 500, "internal_error")
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"
