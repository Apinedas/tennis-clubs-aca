# Arquitectura

La aplicación se compone de tres servicios desplegados: el **frontend** en Vercel,
la **API REST** en Google Cloud Run y la **base de datos y autenticación** en
Supabase. La API es un servicio desacoplado: solo cubre canchas, tarifas y
reservas propias; el resto de la aplicación (cursos, torneos, pagos, perfil,
reserva de cancha) sigue hablando directo con Supabase.

## Despliegue

```mermaid
flowchart LR
    subgraph Cliente
        B["Navegador"]
        PM["Postman / Newman"]
    end

    subgraph Vercel["Vercel — tennis-clubs-aca.vercel.app"]
        N["Next.js 16<br/>Server Components y Server Actions"]
    end

    subgraph GCP["Google Cloud — us-central1"]
        API["Cloud Run: tennis-api<br/>FastAPI · min 0 / max 1 instancias"]
    end

    subgraph SB["Supabase"]
        AUTH["Auth<br/>JWT del usuario"]
        PG["PostgREST + RLS<br/>PostgreSQL"]
        ST["Storage<br/>payment-proofs"]
    end

    B -->|"páginas y formularios"| N
    N -->|"fetch + Bearer, sin caché<br/>canchas, tarifas, mis reservas"| API
    B -->|"fetch + Bearer (CORS)<br/>solo Cancelar reserva"| API
    PM -->|"Bearer"| API

    API -->|"GET /auth/v1/user<br/>valida el token"| AUTH
    API -->|"token del usuario + publishable key<br/>RLS activo"| PG

    B -->|"login, comprobante de pago"| AUTH
    B -->|"sube comprobante"| ST
    N -->|"sesión y el resto de módulos<br/>(reservar, cursos, torneos, pagos)"| PG
```

### Qué pasa por la API y qué no

| Pantalla / módulo | Acceso a datos |
|---|---|
| Canchas (lista y formulario) | **API** (servidor → Cloud Run) |
| Tarifas (lista y formulario) | **API** (la moneda del club se lee directo de Supabase: la API no la entrega) |
| Mis reservas (lectura) | **API** (servidor → Cloud Run) |
| Cancelar reserva | **API, desde el navegador** (es el flujo que ejercita CORS) |
| Subir comprobante de pago | Supabase Storage + RPC, directo |
| Login y sesión | Supabase Auth, directo |
| Reservar, Cursos, Torneos, Pagos, Perfil, Calendario | Supabase, directo (fuera de alcance) |

## Una petición autenticada

```mermaid
sequenceDiagram
    autonumber
    participant U as Navegador
    participant V as Next.js (Vercel)
    participant A as API (Cloud Run)
    participant S as Supabase Auth
    participant P as PostgREST (RLS)

    U->>V: GET /admin/settings/courts (cookie de sesión)
    V->>A: GET /api/v1/clubs/{club}/courts<br/>Authorization: Bearer token
    A->>S: GET /auth/v1/user (token)
    alt token inválido o ausente
        S-->>A: 401
        A-->>V: 401 {"error": {"code": "unauthorized"}}
        V-->>U: redirige a /login
    else Supabase no responde
        A-->>V: 503 service_unavailable
        V-->>U: aviso "No pudimos conectar con el servicio"
    else token válido
        S-->>A: id del usuario
        A->>P: GET /rest/v1/court?club_id=eq.{club}<br/>apikey: publishable · Authorization: Bearer token
        P-->>A: solo las filas que RLS permite
        A-->>V: 200 lista de canchas
        V-->>U: página renderizada
    end
```

## Decisiones

| Decisión | Motivo |
|---|---|
| La API reenvía el **token del usuario** a PostgREST con la **publishable key** | RLS sigue siendo la fuente de verdad de los permisos; la API no puede saltárselo |
| La API **nunca usa la secret key** de Supabase | Un fallo o una fuga en la API no da acceso total a la base. No existe ni el campo de configuración |
| Toda consulta filtra por `club_id` **además** de RLS | Defensa en profundidad: un permiso demasiado amplio en RLS no mezcla clubes |
| Un UPDATE/DELETE que afecta 0 filas se responde **403/404**, nunca éxito | RLS no lanza error en esos casos; sin esto la API diría "borrado" sin borrar nada |
| Formato de error único `{"error": {"code", "message", "details"}}` | El frontend traduce el `code` a sus textos en español; nunca muestra mensajes internos |
| CORS solo para `http://localhost:3000` y `https://tennis-clubs-aca.vercel.app`, configurable por `CORS_ORIGINS` | Solo el flujo de Cancelar reserva llama a la API desde el navegador |
| Cloud Run con `min-instances 0` y `max-instances 1` | Costo cero en reposo y tope de conexiones; el precio es el arranque en frío |
| Timeout del cliente de 15 s | Tolera el arranque en frío (ver [guía de despliegue](./despliegue-cloud-run.md)) |
| `--allow-unauthenticated` en Cloud Run | La autenticación la hace la API (JWT de Supabase); el IAM de Cloud Run bloquearía al navegador |
