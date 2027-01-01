# Matriz de casos de prueba

Fecha de las corridas: **2027-01-01**. Cada caso se prueba en hasta tres capas; una
celda vacía (`—`) significa **que esa capa no lo probó**, no que pase.

| Capa | Qué es | Qué demuestra | Qué **no** demuestra |
|---|---|---|---|
| **Simulado** | PyTest con un Supabase falso en memoria que imita RLS, restricciones y RPC | La lógica de la API: validación, mapeo de errores, filtros por club | Que Supabase real se comporte igual |
| **Supabase real** | `api-service/scripts/live_check.py` con la API **local** contra el Supabase de la copia | La API con Postgres, RLS y Auth reales | El despliegue en Cloud Run |
| **Nube** | La misma verificación (`live_check.py` con `API_BASE_URL`) y la colección Postman con **Newman**, contra la API en **Cloud Run** | El servicio desplegado, de punta a punta | — |

## Resumen de las corridas

| Corrida | Comando | Resultado | Evidencia |
|---|---|---|---|
| PyTest (simulado) | `cd api-service && .venv/bin/python -m pytest -v` | **37 pasan**, 0 fallan | [pytest](./evidencia/pytest-2027-01-01.txt) |
| `live_check.py`, API local, Supabase real | `api-service/.venv/bin/python api-service/scripts/live_check.py` | **39/39** casos OK | [live-check-local](./evidencia/live-check-local-2027-01-01.txt) |
| `live_check.py`, API en Cloud Run | `API_BASE_URL=<url de Cloud Run> … live_check.py` | **39/39** casos OK | [live-check-nube](./evidencia/live-check-nube-2027-01-01.txt) |
| Newman, API en Cloud Run | `newman run postman/tennis-api.postman_collection.json -e <nube>` | **27 peticiones, 54 aserciones, 0 fallos** | [newman-nube](./evidencia/newman-nube-2027-01-01.txt) |
| Newman, API local | ídem con el environment `local` | **27 peticiones, 54 aserciones, 0 fallos** | [newman-local](./evidencia/newman-local-2027-01-01.txt) |
| `npm test` (lib/) | `npm test` | **85 pasan**, 0 fallan | [npm-test](./evidencia/npm-test-2027-01-01.txt) |

Newman, además, se ejecutó una vez con una cancha y una tarifa `TEST-API-PM-resto-*`
sembradas a propósito: la carpeta *Limpieza* las borró (2 aserciones extra) y
después no quedó ningún dato `TEST-API*` en la base. Las reservas que crea
`live_check.py` **no se pueden borrar** (el diseño solo permite cancelarlas): quedan en
estado `cancelled`.

## Matriz

Leyenda de las celdas: `✔ nombre` = caso que pasó (nombre del test de PyTest, ID del
caso de `live_check.py` —G, A, S, B— o nombre de la petición de Newman).

| ID | Caso | Esperado | Simulado (PyTest) | Supabase real (local) | Nube (Cloud Run) | Resultado | Evidencia |
|---|---|---|---|---|---|---|---|
| **General** |||||||||
| T01 | `GET /health` sin token | 200 `{"status":"ok"}` | ✔ health_sin_token | ✔ G1 | ✔ G1, Newman «GET /health» | OK | pytest, live-check-*, newman-nube |
| T02 | Ruta protegida sin token | 401 `unauthorized` + `WWW-Authenticate` | ✔ 401_sin_token | ✔ G2 | ✔ G2, Newman «Sin token → 401» | OK | ídem |
| T03 | Token falso | 401 (validado contra Supabase Auth) | ✔ 401_token_invalido | ✔ G3 | ✔ G3 | OK | pytest, live-check-* |
| T04 | Supabase no responde | 503 `service_unavailable`, no 401 | ✔ 503_si_supabase_no_responde | — | — | Solo simulado | pytest |
| T05 | Error interno | 500 sin detalles; con cabeceras CORS | ✔ 500_sin_detalles, 500_lleva_cabeceras_cors | — (se reprodujo a mano con uvicorn, sin caso fijo) | — | Solo simulado | pytest |
| T06 | Ruta inexistente | 404 con formato único | ✔ ruta_inexistente | — | — | Solo simulado | pytest |
| T07 | Swagger con esquema Bearer | `/docs` 200 y `BearerAuth` en OpenAPI | ✔ swagger_declara_esquema_bearer | — (`/docs` 200 por curl, sin registro) | — (sin registro) | Solo simulado | pytest |
| T08 | CORS: origen permitido / ajeno | Permitido responde `access-control-allow-origin`; ajeno no | ✔ cors_solo_origenes_permitidos | — (curl a mano, sin registro) | Manual: el usuario confirmó «Cancelar reserva» desde el sitio con 200 y CORS correcto | Manual en nube; sin captura guardada | Pendiente: captura de la pestaña Network |
| T09 | La API ignora `SUPABASE_SECRET_KEY` | No se carga aunque esté en el entorno | ✔ ignora_la_secret_key | — | — (ver variables del servicio, guía §4.5) | Solo simulado | pytest |
| **Canchas** |||||||||
| T10 | Listar canchas del club | 200, solo las del club | ✔ listar_canchas_solo_del_club | ✔ A3, S1 | ✔ A3, S1, Newman «Listar canchas» | OK | todas |
| T11 | Crear cancha | 201, `club_id` de la URL | ✔ crear_cancha_201 | ✔ A1 | ✔ A1, Newman «Crear cancha» | OK | todas |
| T12 | Leer cancha por id | 200 | — | ✔ A2 | ✔ A2, Newman «Leer cancha por id» | OK | live-check-*, newman-nube |
| T13 | Editar cancha (PATCH parcial) | 200, solo cambia lo enviado | ✔ patch_parcial_y_delete_204 | ✔ A4 | ✔ A4, Newman «Editar cancha» | OK | todas |
| T14 | Borrar cancha | 204 | ✔ patch_parcial_y_delete_204 | ✔ Z1 (indirecto: la limpieza) | ✔ Newman «Borrar la cancha creada», Z1 | OK | pytest, newman-nube |
| T15 | Cancha duplicada | 409 `conflict` | ✔ 409_cancha_duplicada | ✔ A5 | ✔ A5, Newman «Cancha duplicada → 409» | OK | todas |
| T16 | Cancha con nombre vacío y superficie inválida | 400 `validation_error` con detalle por campo | ✔ 400_cancha_invalida | ✔ A7 | ✔ A7, Newman «Cancha inválida → 400» | OK | todas |
| T17 | Id que no es UUID | 400 | ✔ 400_uuid_invalido_en_ruta | — | ✔ Newman «Id que no es UUID → 400» | OK (simulado y nube) | pytest, newman-nube |
| T18 | PATCH vacío o con `null` en campo obligatorio | 400 | ✔ 400_patch_vacio_y_null | — | — | Solo simulado | pytest |
| T19 | JSON malformado | 400 | ✔ 400_json_malformado | — | — | Solo simulado | pytest |
| T20 | Cancha inexistente o de otro club | 404 `not_found` | ✔ 404_cancha_inexistente_y_de_otro_club | ✔ A6 (PATCH) | ✔ A6, Newman «Cancha inexistente → 404» | OK | todas |
| T21 | Alumno crea cancha | 403 `forbidden` | ✔ 403_alumno_no_puede_crear | ✔ S2 | ✔ S2 | OK | pytest, live-check-* |
| T22 | Alumno edita cancha (RLS afecta 0 filas) | 403, la cancha no cambia | ✔ 403_patch_sin_permiso… | ✔ S3, S5 | ✔ S3, S5 | OK | pytest, live-check-* |
| T23 | Alumno borra cancha (RLS afecta 0 filas) | 403, la cancha sigue | ✔ 403_delete_sin_permiso… | ✔ S4 | ✔ S4 | OK | pytest, live-check-* |
| T24 | Borrar cancha con tarifa asociada | 409 `conflict` | ✔ 409_delete_cancha_con_tarifas | ✔ A14 | ✔ A14, Newman «Borrar cancha con tarifa asociada → 409» | OK | todas |
| **Tarifas** |||||||||
| T25 | Crear tarifa (días normalizados) | 201, `weekdays` sin repetidos y ordenados | ✔ crear_tarifa_normaliza_dias | ✔ A8 | ✔ A8, Newman «Crear tarifa» | OK | todas |
| T26 | Leer tarifa por id | 200 | — | ✔ A9 | ✔ A9, Newman «Leer tarifa por id» | OK | live-check-*, newman-nube |
| T27 | Editar tarifa (PATCH parcial) | 200, cambia solo el precio | ✔ patch_tarifa_valida_el_resultado_final | ✔ A10 | ✔ A10, Newman «Editar tarifa» | OK | todas |
| T28 | PATCH que deja cancha y superficie a la vez | 400 (se valida el resultado final) | ✔ patch_tarifa_valida_el_resultado_final | ✔ A11 | ✔ A11, Newman «Tarifa con cancha y superficie a la vez → 400» | OK | todas |
| T29 | Tarifa con cancha inexistente (o de otro club) | 400 (FK en POST), no 409 | ✔ 400_tarifa_con_cancha_de_otro_club_en_post | ✔ A12 | ✔ A12, Newman «Tarifa con cancha inexistente → 400» | OK | todas |
| T30 | Horas invertidas, precio o días inválidos | 400 | ✔ 400_tarifa_horas_precio_y_asignacion | ✔ A13 (solo horas) | ✔ A13 (solo horas) | OK (precio y días solo en simulado) | pytest, live-check-* |
| T31 | Tarifa con `service` `course`/`tournament`: se lista y se edita sin perderlo | 200 y `service` conservado | ✔ listar_tarifas_con_service…, editar_tarifa_de_curso… | — (el fallo se **descubrió** en la primera corrida real y se corrigió; no hay caso fijo) | — | Solo simulado | pytest |
| T32 | Alumno edita o borra tarifa (0 filas) | 403, la tarifa no cambia | ✔ 403_alumno_no_puede_editar_ni_borrar_tarifa | ✔ S6, S7, S8 | ✔ S6, S7, S8 | OK | pytest, live-check-* |
| T33 | Tarifa inexistente | 404 | ✔ 404_tarifa_inexistente | — | ✔ Newman «Tarifa borrada → 404» | OK (simulado y nube) | pytest, newman-nube |
| T34 | Borrar tarifa | 204 sin cuerpo | — | ✔ Z1 (indirecto) | ✔ Newman «Borrar tarifa», Z1 | OK | live-check-*, newman-nube |
| **Reservas** |||||||||
| T35 | Mis reservas: cancha y clase, con `policy` y `timezone` | 200, ambas en una lista por fecha | ✔ mis_reservas_une_canchas_y_clases_con_policy | ✔ B1, B4, B5 | ✔ B1, B4, B5, Newman «Mis reservas» | OK | todas |
| T36 | Cancelar una reserva propia | 200 `cancelled` y se ve cancelada en Mis reservas | ✔ cancelar_reserva_ok | ✔ B9, B10 (cancha y clase) | ✔ B9, B10; además manual desde el navegador (200, CORS) | OK | pytest, live-check-* |
| T37 | Cancelar con `club_id` de otro club | 404 y **no se llama a la RPC** | ✔ cancelar_reserva_de_otro_club… | ✔ B6 (404; que no se llamó la RPC solo lo comprueba el simulado) | ✔ B6 (ídem) | OK | pytest, live-check-* |
| T38 | Cancelar una reserva que el usuario no ve | 404 y no se llama a la RPC | ✔ cancelar_reserva_invisible… | — | — | Solo simulado | pytest |
| T39 | Cancelar una reserva inexistente | 404 | ✔ (T38 cubre la ruta) | ✔ B7 | ✔ B7, Newman «Cancelar reserva inexistente → 404» | OK | live-check-*, newman-nube |
| T40 | Cancelar sin token | 401 | ✔ cancelar_requiere_token | ✔ B8 | ✔ B8 | OK | pytest, live-check-* |
| T41 | Cancelar con `self_cancel_allowed = false` | 403 y no se llama a la RPC | ✔ cancelar_respeta_self_cancel_allowed | — (exigiría cambiar la política del club real) | — | Solo simulado | pytest |
| **Frontend** |||||||||
| T42 | Cliente de la API: token Bearer, 204, timeout, API caída, cuerpo no JSON, traducción de códigos a textos | Comportamiento descrito | `npm test`: `lib/api/client.test.ts`, `messages.test.ts` (no usa Supabase) | — | — | OK (unitario) | npm-test |
| T43 | Canchas, Tarifas y Mis reservas desde la interfaz: crear, editar, activar, borrar, cancelar | Funciona como antes | — | — | Manual: el usuario probó los formularios y la cancelación en el navegador con la API local (Etapa 2); la cancelación también contra Cloud Run (Etapa 3). Crear, editar y borrar contra Cloud Run no tiene registro propio | Manual; sin captura guardada | Pendiente: capturas |
| T44 | API caída: las tres pantallas muestran un aviso sin romperse | Aviso «No pudimos conectar con el servicio…» | — | Verificado en la Etapa 2 con un script temporal (no conservado) | — | Sin evidencia guardada | — |

## Tiempos (Cloud Run)

| Medición | Valor | Cómo se midió |
|---|---|---|
| `GET /health`, dos peticiones seguidas | 0,26 s y 0,25 s | `curl -w '%{time_total}'` desde la máquina de desarrollo. **No fue arranque en frío** (la instancia ya estaba activa) |
| Corrida completa de Newman (27 peticiones) | 4,8 s en total; media de respuesta 166 ms según Newman | [newman-nube](./evidencia/newman-nube-2027-01-01.txt). Newman también imprime un mínimo negativo (`-2656000µs`): es un artefacto de su medición, así que solo se citan el total y la media |
| Arranque en frío | **Sin medir** | Ver [guía de despliegue](./despliegue-cloud-run.md), «Arranque en frío» |

## Casos que quedan sin probar

- **503 y 500 contra Supabase real o la nube** (T04, T05): solo en el simulado.
- **`self_cancel_allowed = false` con datos reales** (T41) y la solicitud de clase del propio alumno: el club de pruebas tiene el módulo `lessons` apagado, así que las clases se crearon a nombre del alumno desde una cuenta admin.
- **Listar en un club donde el usuario no es miembro**: solo hay un club con ambos usuarios de prueba; RLS devolvería una lista vacía, pero no se probó.
- **Arranque en frío real** y el límite de duración de las funciones de Vercel.
- **El rol alumno en Newman**: la colección usa solo el admin de prueba. Los 403 se cubren en PyTest y en `live_check.py`.
