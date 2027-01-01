# Endpoints de la API

Base: `https://tennis-api-404405927970.us-central1.run.app` (nube) ·
`http://localhost:8000` (local). Swagger interactivo en `/docs`, con el esquema
**Bearer**. Todos los `{club_id}`, `{court_id}`, `{rate_id}` y `{booking_id}` son
UUID; si no lo son, la respuesta es 400.

## Autenticación

Cada ruta (salvo `/health`) exige `Authorization: Bearer <access_token>`, el JWT que
entrega Supabase Auth al iniciar sesión. La API lo valida contra Supabase y lo
reenvía a PostgREST, de modo que **RLS decide qué se puede leer y escribir**. La
columna "Quién" resume lo que RLS permite; la API no lo decide por su cuenta.

## Tabla de endpoints

| Método | Ruta | Qué hace | Quién | Éxito | Errores posibles | Lo usa |
|---|---|---|---|---|---|---|
| GET | `/health` | Estado del servicio | Público | 200 `{"status":"ok"}` | — | Comprobación de despliegue |
| GET | `/api/v1/clubs/{club_id}/courts` | Lista las canchas del club, por nombre | Miembro del club | 200 lista | 400, 401, 503 | Admin → Canchas; Admin → Tarifas (selector) |
| GET | `/api/v1/clubs/{club_id}/courts/{court_id}` | Una cancha | Miembro del club | 200 | 400, 401, 404, 503 | — |
| POST | `/api/v1/clubs/{club_id}/courts` | Crea una cancha | Admin del club | 201 + cancha | 400, 401, 403, 409, 503 | Admin → Canchas (formulario) |
| PATCH | `/api/v1/clubs/{club_id}/courts/{court_id}` | Edita campos sueltos (parcial) | Admin del club | 200 + cancha | 400, 401, 403, 404, 409, 503 | Admin → Canchas (editar, activar/desactivar) |
| DELETE | `/api/v1/clubs/{club_id}/courts/{court_id}` | Borra una cancha | Admin del club | 204 | 400, 401, 403, 404, 409, 503 | Admin → Canchas (borrar) |
| GET | `/api/v1/clubs/{club_id}/rates` | Lista las tarifas del club | Miembro del club | 200 lista | 400, 401, 503 | Admin → Tarifas |
| GET | `/api/v1/clubs/{club_id}/rates/{rate_id}` | Una tarifa | Miembro del club | 200 | 400, 401, 404, 503 | — |
| POST | `/api/v1/clubs/{club_id}/rates` | Crea una tarifa | Admin del club | 201 + tarifa | 400, 401, 403, 503 | Admin → Tarifas (formulario) |
| PATCH | `/api/v1/clubs/{club_id}/rates/{rate_id}` | Edita campos sueltos; valida el resultado final | Admin del club | 200 + tarifa | 400, 401, 403, 404, 503 | Admin → Tarifas (editar, activar/desactivar) |
| DELETE | `/api/v1/clubs/{club_id}/rates/{rate_id}` | Borra una tarifa | Admin del club | 204 | 400, 401, 403, 404, 409, 503 | Admin → Tarifas (borrar) |
| GET | `/api/v1/clubs/{club_id}/bookings/me` | Reservas de cancha y clases del usuario, con `policy` y `timezone` | Miembro del club | 200 | 400, 401, 404, 503 | Alumno → Mis reservas |
| POST | `/api/v1/clubs/{club_id}/bookings/{booking_id}/cancel` | Cancela una reserva (RPC `cancel_booking`) | Dueño de la reserva, su entrenador o un admin | 200 `{"id","status":"cancelled"}` | 400, 401, 403, 404, 503 | Alumno → Mis reservas (botón, **desde el navegador**) |

Todas las respuestas de error además pueden ser **500** (error interno, sin
detalles) cuando algo inesperado falla.

## Cuerpos

**Cancha** (`POST` exige `name` y `surface`; `PATCH` acepta cualquier subconjunto, al
menos un campo):

```json
{ "name": "Cancha 1", "surface": "clay", "covered": true, "has_lighting": false,
  "notes": "Junto al gimnasio", "active": true }
```

`surface`: `clay | hard | grass | carpet | other`. `name`: 1–120 caracteres.
`notes`: hasta 1000; vacío se guarda como `null`.

**Tarifa** (`POST` exige `name`, `start_time`, `end_time`, `weekdays`, `price_amount`):

```json
{ "name": "Mañanas", "court_id": null, "surface": "hard", "category": null,
  "service": null, "start_time": "08:00", "end_time": "12:00",
  "weekdays": [1, 3, 5], "price_amount": 25000, "active": true }
```

- Aplica a **una cancha** (`court_id`) **o** a una superficie (`surface`), nunca a ambas.
- `category`: `member | non_member | null` (`null` = todas).
  `service`: `singles | doubles | lesson | course | tournament | null` (`null` = todos).
- `start_time` / `end_time`: `HH:MM`, con fin posterior al inicio. `weekdays`: 1–7, se
  normalizan (sin repetidos, ordenados). `price_amount`: entero ≥ 0.
- En `PATCH`, las reglas entre campos se comprueban sobre el **resultado final**: enviar
  `surface` a una tarifa que ya tiene `court_id` da 400.

**Mis reservas** (`GET .../bookings/me`):

```json
{ "items": [ { "id": "…", "kind": "court", "type": "singles", "status": "confirmed",
               "starts_at": "…", "ends_at": "…", "court_name": "Cancha 1",
               "counterpart_name": null, "payment_status": "unpaid",
               "payment_rejection_note": null } ],
  "policy": { "cancellation_hours": 24, "self_cancel_allowed": true },
  "timezone": "America/Bogota" }
```

`kind` es `court` o `lesson`; en las clases, `counterpart_name` es el entrenador.

## Formato único de errores

```json
{ "error": { "code": "conflict", "message": "Ya existe un registro con esos datos.", "details": null } }
```

| HTTP | `error.code` | Cuándo |
|---|---|---|
| 400 | `validation_error` | Cuerpo o campos inválidos (reemplaza el 422 de FastAPI), UUID mal formado, PATCH vacío, referencia inexistente en POST/PATCH (FK `23503`), violación de `check`/`not null` (`23514`, `23502`, `22P02`). `details` lista `{field, message}` |
| 401 | `unauthorized` | Sin token, token inválido o vencido. Incluye `WWW-Authenticate: Bearer` |
| 403 | `forbidden` | Sin permiso: RLS rechazó la operación, o el club no permite cancelar por cuenta propia. **También** cuando un UPDATE/DELETE afecta 0 filas de una fila visible |
| 404 | `not_found` | El recurso no existe, **no es visible para el usuario** o es de otro club. En escrituras, una fila visible pero sin permiso da 403, no 404. También rutas inexistentes |
| 409 | `conflict` | Duplicado (`23505`) o borrar algo con dependencias (FK `23503` en DELETE: una cancha con tarifas o reservas, una tarifa usada por un curso o torneo) |
| 500 | `internal_error` | Error inesperado. Sin detalles internos en la respuesta; la traza va a los logs |
| 503 | `service_unavailable` | Supabase no responde o dio timeout. **Nunca** se responde 401 en este caso |

`message` de la API es informativo; el frontend no lo muestra, traduce el `code` y el
estado HTTP a sus propios textos en español.
