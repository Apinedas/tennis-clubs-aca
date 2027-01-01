# Academia de Tenis

SaaS multi-club para administrar un club de tenis: reservas de cancha, clases con
entrenador, cursos grupales, torneos y pagos con comprobante. Cada club tiene su
propio microsite público (`/club/[slug]`) y su propia configuración (canchas,
tarifas, módulos activos).

## Stack

- **Frontend**: Next.js 16 (App Router, Turbopack) + React 19 + TypeScript
  estricto + Tailwind CSS 4
- **Backend/DB**: Supabase (Postgres + Auth + Storage) — todo el acceso a datos
  pasa por RLS y RPCs `security definer`, no hay ORM
- **API REST** (`api-service/`): Python 3.12 + FastAPI + httpx, desacoplada del
  frontend. Cubre canchas, tarifas y mis reservas
- **Deploy**: Vercel (app) + Google Cloud Run (API) + Supabase (proyecto hosteado)

Convenciones completas de desarrollo, alcance de cada módulo y decisiones de
producto: ver [CLAUDE.md](./CLAUDE.md).

## Arquitectura

```mermaid
flowchart LR
    B["Navegador"] -->|páginas y formularios| N["Next.js en Vercel"]
    N -->|"fetch + Bearer"| API["API FastAPI<br/>Cloud Run"]
    B -->|"fetch + Bearer (CORS)<br/>solo Cancelar reserva"| API
    API -->|"valida el token"| AUTH["Supabase Auth"]
    API -->|"token del usuario<br/>RLS activo"| PG["Supabase<br/>Postgres + RLS"]
    N -->|"resto de módulos"| PG
    B -->|login y comprobantes| AUTH
```

**Canchas, Tarifas y Mis reservas** pasan por la API; el resto de la aplicación
(reservar, cursos, torneos, pagos, perfil) sigue hablando directo con Supabase. La API
reenvía el token del usuario a Supabase con la publishable key, así que **RLS sigue
siendo quien decide los permisos**, y nunca usa la secret key.

Detalle en [`docs/`](./docs/):
[arquitectura](./docs/arquitectura.md) ·
[MER](./docs/mer.md) ·
[endpoints](./docs/endpoints.md) ·
[matriz de pruebas](./docs/matriz-pruebas.md) ·
[despliegue en Cloud Run](./docs/despliegue-cloud-run.md).

## Requisitos previos

- Node.js 20+
- Python 3.12 (solo para la API en `api-service/`)
- Un proyecto de Supabase (gratis sirve) — este repo no corre contra Postgres
  local, siempre apunta a un proyecto remoto
- [Supabase CLI](https://supabase.com/docs/guides/cli) para aplicar migraciones
  y generar tipos (`npm i -g supabase` o `npx supabase`)

## Instalación

```bash
npm install
cp .env.local.example .env.local
```

Completa `.env.local` con las credenciales del proyecto de Supabase (Project
Settings → API Keys):

| Variable | De dónde sale | Dónde se usa |
|---|---|---|
| `NEXT_PUBLIC_SUPABASE_URL` | API Keys | cliente (browser + server) |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | API Keys | cliente (browser + server) |
| `NEXT_PUBLIC_API_URL` | URL de la API, sin barra final (`http://localhost:8000` en local; la URL de Cloud Run en Vercel) | servidor y navegador. Se incrusta al construir: cambiarla exige un nuevo build |
| `SUPABASE_SECRET_KEY` | API Keys | solo scripts (`seed-dev.mjs`, `seed-demo.mjs`) — nunca en el navegador **ni en la API** |

Vincula el CLI a tu proyecto y aplica el esquema:

```bash
npx supabase link --project-ref <tu-project-ref>
npx supabase db push          # aplica supabase/migrations/*.sql
npx supabase gen types typescript --project-id <tu-project-ref> > lib/database.types.ts
```

(Opcional) datos de prueba — crea un club y usuarios cubriendo cada rol:

```bash
node --env-file=.env.local scripts/seed-dev.mjs --yes
```

El script imprime los correos creados al final; la contraseña de todas las
cuentas de prueba es la misma y queda fijada en el propio script
(`scripts/seed-dev.mjs`).

## Correr en local

Hacen falta **dos procesos**: la API y el frontend.

**1. API** (primera vez: crear el entorno y su configuración):

```bash
cd api-service
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env        # completar SUPABASE_URL y SUPABASE_PUBLISHABLE_KEY
.venv/bin/uvicorn app.main:app --port 8000 --reload
```

| Variable de la API (`api-service/.env`) | Para qué |
|---|---|
| `SUPABASE_URL` | Proyecto de Supabase |
| `SUPABASE_PUBLISHABLE_KEY` | La **publishable** key. La API no usa ni acepta la secret key |
| `CORS_ORIGINS` | Orígenes del navegador permitidos, separados por coma (por defecto `http://localhost:3000` y `https://tennis-clubs-aca.vercel.app`) |

Swagger en http://localhost:8000/docs (botón **Authorize**, con el access token de un usuario).

**2. Frontend** (con `NEXT_PUBLIC_API_URL=http://localhost:8000` en `.env.local`;
si ya estaba corriendo, reinícialo):

```bash
npm run dev
```

http://localhost:3000

## Scripts

| Comando | Qué hace |
|---|---|
| `npm run dev` | Servidor de desarrollo (Turbopack) |
| `npm run build` | Build de producción — incluye type-check completo |
| `npm start` | Sirve el build de producción |
| `npm run lint` | ESLint |
| `npm test` | Pruebas unitarias (`node --test`) sobre `lib/**/*.test.ts` |

## Pruebas automatizadas

Hay cuatro niveles; la [matriz de pruebas](./docs/matriz-pruebas.md) dice qué cubre
cada uno y qué **no**:

| Nivel | Comando | Qué prueba |
|---|---|---|
| Unitarias del frontend | `npm test` | Módulos puros de `lib/` (slots, tarifas, torneos, roles) y el cliente de la API (`lib/api/`) |
| API con Supabase **simulado** | `cd api-service && .venv/bin/python -m pytest` | Los endpoints: éxito, 400, 401, 403, 404, 409, 503 y 500, sin red |
| API contra Supabase **real** | `cd api-service && .venv/bin/python scripts/live_check.py` | Lo mismo con Postgres, RLS y Auth reales; levanta su propia API, o usa `API_BASE_URL=<url>` para probar la de Cloud Run |
| Colección **Postman** | `npx newman run postman/tennis-api.postman_collection.json -e <environment>` | 27 peticiones con aserciones, local o en la nube |

`live_check.py` y Newman necesitan un usuario admin (y, para `live_check.py`, un
alumno) de un club de pruebas. `live_check.py` lee `TEST_ADMIN_EMAIL`,
`TEST_STUDENT_EMAIL` y `TEST_PASSWORD` de `api-service/.env.test.local` (ignorado por
git). Ambos crean solo datos con prefijo `TEST-API` y los borran al terminar; las
reservas no se pueden borrar, solo cancelar.

**Postman/Newman.** Importa `postman/tennis-api.postman_collection.json` y uno de los
environments (`local` o `nube`). Completa en el environment `supabaseUrl`,
`supabaseKey` (la publishable), `adminEmail`, `adminPassword` y `clubId`; los archivos
del repositorio los traen vacíos a propósito. La primera petición inicia sesión y
guarda el token; la última carpeta limpia lo creado. Con Newman, guarda una copia del
environment con tus datos **fuera del repositorio**.

Las capas de componentes y Server Actions se verifican a mano contra un proyecto
Supabase real.

Cobertura de `npm test` (`node --test --experimental-test-coverage`): 100%
líneas/funciones, ~93% ramas, sobre los archivos de `lib/` que tienen `*.test.ts`
(incluye `lib/api/client.ts` y `messages.ts`; `server.ts` y `browser.ts` son
adaptadores finos sin prueba unitaria).

## Estructura

```
app/
  (auth)/          login, registro
  (app)/
    admin/         panel de administración (route group (nav) = sidebar compartido)
    coach/         vista de entrenador
    student/       vista de alumno
  actions/         Server Actions, una por módulo de negocio
  club/[slug]/     microsite público de un club (sin login)
components/        UI compartida (shadcn-like, propia)
lib/               lógica pura y testeada (slots, tarifas, bracket de torneos, auth/roles)
  api/             cliente de la API (servidor y navegador) y traducción de errores
api-service/       API REST en FastAPI: app/, tests/ (PyTest), scripts/live_check.py, Dockerfile
postman/           colección Postman v2.1 y environments (local y nube), sin credenciales
docs/              arquitectura, MER, endpoints, matriz de pruebas, guía de Cloud Run y evidencia
supabase/
  migrations/      esquema, RLS y RPCs — una fuente de verdad, aplicado con `db push`
scripts/           seed-dev.mjs (cuentas base) y seed-demo.mjs (datos de demo)
design/            referencias de diseño exportadas de Stitch
```

## Módulos implementados

1. Auth y roles (admin, entrenador, alumno), multi-club por persona
2. Calendario de clases y reservas de cancha (con política de reserva configurable)
3. Perfil de alumno
4. Pagos — comprobante subido por el alumno, revisión manual del admin
5. Cursos — clases grupales recurrentes con cupo y asistencia
6. Torneos — eliminación directa, round robin o grupos + eliminatoria

Detalle de alcance y decisiones de cada uno en [CLAUDE.md](./CLAUDE.md).

## Despliegue

- **Frontend**: Vercel, desde `main`. Necesita `NEXT_PUBLIC_API_URL`.
- **API**: Google Cloud Run (proyecto `tennis-clubs-aca`, servicio `tennis-api`,
  `us-central1`, 0 a 1 instancia). Guía paso a paso, incluido el permiso
  `roles/run.builder` que hizo falta, logs, redespliegue y borrado:
  [`docs/despliegue-cloud-run.md`](./docs/despliegue-cloud-run.md).
- **Base de datos**: Supabase, con migraciones aplicadas por `supabase db push`.

Orden al desplegar un cambio que toca la API: primero la API, luego la variable en
Vercel y, al final, unir a `main`.

