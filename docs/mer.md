# Modelo entidad-relación (alcance de la API)

Solo las siete tablas que toca la API REST: `club`, `person`, `membership`,
`court`, `rate`, `booking` y `booking_policy`. Las columnas y relaciones salen de
las migraciones en [`supabase/migrations/`](../supabase/migrations/) y de
[`lib/database.types.ts`](../lib/database.types.ts); no se cambió el esquema.

```mermaid
erDiagram
    club ||--o{ membership : "tiene socios"
    person ||--o{ membership : "pertenece a clubes"
    club ||--o{ court : "tiene canchas"
    club ||--o{ rate : "define tarifas"
    court |o--o{ rate : "tarifa de una cancha (opcional)"
    club ||--o{ booking : "registra reservas"
    court ||--o{ booking : "se reserva"
    membership |o--o{ booking : "alumno (person_id)"
    membership |o--o{ booking : "entrenador (coach_id)"
    person |o--o{ booking : "created_by"
    person |o--o{ booking : "payment_reviewed_by"
    club ||--|| booking_policy : "configura"
    club |o--o{ person : "club activo"

    club {
        uuid id PK
        text slug UK
        text name
        text timezone
        text currency
        text brand_color
        boolean open_registration
        text address
        text contact_email
        text contact_phone
        text logo_url
        timestamptz created_at
    }

    person {
        uuid id PK "igual a auth.users.id"
        text full_name
        text phone
        uuid active_club_id FK
        timestamptz created_at
    }

    membership {
        uuid person_id PK, FK
        uuid club_id PK, FK
        club_role_array roles "admin, coach, student"
        boolean active
        text member_number
        text title
        timestamptz created_at
    }

    court {
        uuid id PK
        uuid club_id FK
        text name "unico por club"
        court_surface surface "clay, hard, grass, carpet, other"
        boolean active
        boolean covered
        boolean has_lighting
        text notes
    }

    rate {
        uuid id PK
        uuid club_id FK
        uuid court_id FK "nulo = todas las canchas"
        text name
        rate_category category "nulo = todas"
        booking_type service "nulo = todos"
        court_surface surface "excluyente con court_id"
        time start_time
        time end_time
        smallint_array weekdays "1 a 7"
        integer price_amount
        boolean active
    }

    booking {
        uuid id PK
        uuid club_id FK
        uuid court_id FK
        uuid person_id FK "alumno o socio"
        uuid coach_id FK
        text guest_name
        booking_type type "nulo solo en bloqueos"
        booking_status status "confirmed, cancelled, blocked, pending"
        timestamptz starts_at
        timestamptz ends_at
        text notes
        uuid created_by FK
        timestamptz created_at
        payment_status payment_status "unpaid, pending_review, paid"
        text payment_proof_path
        text payment_rejection_note
        timestamptz payment_reviewed_at
        uuid payment_reviewed_by FK
        uuid course_id "modulo fuera de alcance"
        uuid tournament_match_id "modulo fuera de alcance"
    }

    booking_policy {
        uuid club_id PK, FK
        integer slot_minutes
        integer min_advance_hours
        integer max_advance_days
        integer cancellation_hours
        boolean self_cancel_allowed
        boolean accept_guests
    }
```

## Reglas en las que se apoya la API

| Regla | Dónde vive | Cómo la refleja la API |
|---|---|---|
| Una cancha se identifica por `(id, club_id)`; el nombre es único por club | `unique (club_id, name)` | Duplicado → **409** |
| Una tarifa apunta a una cancha **o** a una superficie, nunca a ambas | `check (court_id is null or surface is null)` | Se valida sobre el resultado final del PATCH → **400** |
| `rate.court_id` debe ser una cancha **del mismo club** | FK compuesta `(court_id, club_id)` | POST/PATCH con cancha ajena o inexistente → **400**; borrar una cancha con tarifas → **409** |
| `booking` referencia `court`, `membership` (alumno) y `membership` (entrenador) por clave compuesta con `club_id` | FKs compuestas | No se pueden mezclar entidades de clubes distintos |
| Las reservas no se borran: se pasan a `cancelled` | Sin política `DELETE`; RPC `cancel_booking` | `POST .../bookings/{id}/cancel` |
| Política de cancelación del club | `booking_policy.self_cancel_allowed` | Si es `false`, cancelar → **403** |
| Lectura solo para miembros; escritura solo para `admin` | RLS (`is_member`, `has_role`) | Un UPDATE/DELETE sin permiso afecta 0 filas: la API responde **403**, nunca éxito |

## Notas

- `club_role_array` y `smallint_array` son `club_role[]` y `smallint[]` en
  PostgreSQL; el lenguaje de Mermaid no admite `[]` en el tipo de una columna.
- `booking_type` tiene cinco valores (`singles`, `doubles`, `lesson`, `course`,
  `tournament`); los dos últimos los agregaron Cursos y Torneos. Por eso una
  tarifa puede tener `service = course`.
- `booking.course_id` y `booking.tournament_match_id` enlazan con tablas de
  módulos fuera del alcance de la API y no se dibujan.
- `person.id` es a la vez PK y FK a `auth.users` (esquema `auth` de Supabase,
  tampoco dibujado).
