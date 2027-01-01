# Despliegue de la API en Cloud Run

Guía paso a paso para publicar `api-service` como servicio **`tennis-api`** en el
proyecto **`tennis-clubs-aca`**, región **`us-central1`**, desde Cloud Shell.

> **Estado.** Esta guía se ejecutó de verdad: la API quedó desplegada en
> `https://tennis-api-404405927970.us-central1.run.app` y el sitio de Vercel
> (`https://tennis-clubs-aca.vercel.app`) la consume. Para que el despliegue
> funcionara hubo que añadir un permiso que la guía original no incluía: ver
> [Problemas encontrados](#problemas-encontrados-en-el-despliegue-real). Lo que
> **no** se ha medido todavía es el arranque en frío real (ver más abajo).
>
> Quien redacta esta guía no ejecutó `gcloud`: los pasos los corrió el dueño del
> proyecto. Lo que se verificó desde aquí es la API ya desplegada, con
> [Newman y `live_check.py`](./matriz-pruebas.md).

## Orden de trabajo

1. Desplegar la API en Cloud Run.
2. Probar `/health` (y 401, CORS).
3. Crear `NEXT_PUBLIC_API_URL` en Vercel y probar con el _preview_ de la rama.
4. **Solo después**, unir `feat/api-service` a `main`.

Si se invierte el orden, Vercel desplegará a producción un frontend que apunta a
una API que aún no existe.

---

## 0. Antes de empezar

- Cuenta de Google Cloud con **facturación activada** en el proyecto
  `tennis-clubs-aca` (Cloud Run y Cloud Build la exigen, aunque el uso cabe en la
  capa gratuita con `min-instances 0`).
- La rama **`feat/api-service` debe estar en GitHub** (`git push -u origin
  feat/api-service`). Subir una rama que no es `main` crea un _preview_ en Vercel,
  pero **no toca producción**.
- Tus valores de Supabase (Project Settings → API Keys): `SUPABASE_URL` y la
  **publishable key** (`sb_publishable_...`).
- **Nunca** pongas la secret key de Supabase en Cloud Run: la API no la usa.

## 1. Preparar el proyecto (Cloud Shell)

Abre https://shell.cloud.google.com y ejecuta:

```bash
gcloud config set project tennis-clubs-aca
gcloud config set run/region us-central1

gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com
```

Concede a la cuenta de servicio de Compute Engine el rol **`roles/run.builder`**.
`gcloud run deploy --source` construye la imagen con esa cuenta, y sin el rol el
despliegue falla por permisos (es lo que ocurrió en el despliegue real):

```bash
PROJECT_NUMBER=$(gcloud projects describe tennis-clubs-aca --format 'value(projectNumber)')

gcloud projects add-iam-policy-binding tennis-clubs-aca \
  --member "serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role "roles/run.builder"
```

**Comprueba:** `gcloud config get-value project` imprime `tennis-clubs-aca`, y el
rol aparece en IAM (Consola → IAM y administración → IAM) para la cuenta
`…-compute@developer.gserviceaccount.com`.

## 2. Clonar la rama

```bash
git clone --branch feat/api-service --single-branch \
  https://github.com/Apinedas/tennis-clubs-aca.git
cd tennis-clubs-aca
ls api-service/Dockerfile      # debe existir
```

Si el repositorio es privado, `git clone` pedirá usuario y un _personal access
token_ de GitHub como contraseña.

## 3. Desplegar

`gcloud run deploy --source` construye la imagen con Cloud Build usando el
`Dockerfile` de `api-service` y crea el servicio.

### El problema de las comas

`--set-env-vars` separa las variables con comas, pero `CORS_ORIGINS` **lleva comas
en su propio valor**. Escrito de la forma obvia, gcloud lo parte en dos variables
y falla. Hay dos formas seguras:

**Opción A (recomendada): delimitador alterno `^@^`.** El prefijo `^@^` le dice a
gcloud que separe con `@` en lugar de coma; las comas del valor quedan intactas.

```bash
gcloud run deploy tennis-api \
  --source ./api-service \
  --region us-central1 \
  --allow-unauthenticated \
  --min-instances 0 \
  --max-instances 1 \
  --cpu-boost \
  --memory 512Mi \
  --timeout 60 \
  --set-env-vars "^@^SUPABASE_URL=https://TU-REF.supabase.co@SUPABASE_PUBLISHABLE_KEY=sb_publishable_TU_CLAVE@CORS_ORIGINS=http://localhost:3000,https://tennis-clubs-aca.vercel.app"
```

Reemplaza `TU-REF` y `sb_publishable_TU_CLAVE`. El delimitador `@` debe ser un
carácter que no aparezca en ningún valor (aquí no aparece).

**Opción B: archivo de variables.** Sin problema de comas, y queda legible.

```bash
cat > /tmp/env.yaml <<'YAML'
SUPABASE_URL: "https://TU-REF.supabase.co"
SUPABASE_PUBLISHABLE_KEY: "sb_publishable_TU_CLAVE"
CORS_ORIGINS: "http://localhost:3000,https://tennis-clubs-aca.vercel.app"
YAML

gcloud run deploy tennis-api \
  --source ./api-service \
  --region us-central1 \
  --allow-unauthenticated \
  --min-instances 0 --max-instances 1 \
  --cpu-boost --memory 512Mi --timeout 60 \
  --env-vars-file /tmp/env.yaml

rm /tmp/env.yaml
```

Qué hace cada opción:

| Opción | Por qué |
|---|---|
| `--min-instances 0` | Escala a cero cuando no hay tráfico: no se paga por estar inactivo (ver "Arranque en frío"). |
| `--max-instances 1` | Tope de costo y de conexiones a Supabase. |
| `--allow-unauthenticated` | Sin esto, Cloud Run rechaza con 403 las peticiones del navegador antes de llegar a la API. La API **sí** exige autenticación: valida cada token de Supabase Auth. |
| `--cpu-boost` | Más CPU durante el arranque: acorta el arranque en frío. |
| `--timeout 60` | Segundos máximos por petición (el valor por defecto es 300). |
| _(sin `--port`)_ | Cloud Run inyecta `PORT`; el `Dockerfile` ya lo lee. |

La primera vez, gcloud pregunta si crea el repositorio de Artifact Registry
`cloud-run-source-deploy`: responde **Y**. El despliegue tarda unos minutos.

**Comprueba:** al terminar imprime `Service URL: https://tennis-api-XXXX-uc.a.run.app`.
Guárdala:

```bash
URL=$(gcloud run services describe tennis-api --region us-central1 \
  --format 'value(status.url)')
echo "$URL"
```

> Si `--allow-unauthenticated` falla con un error de política de la organización
> (_domain restricted sharing_), tu cuenta de Google Workspace lo bloquea: usa
> una cuenta personal o pide al administrador que lo permita.

## 4. Verificar la API

### 4.1 `/health`

```bash
curl -s -w '\nHTTP %{http_code}\n' "$URL/health"
```

**Esperado:** `{"status":"ok"}` y `HTTP 200`. También ábrelo en el navegador.

### 4.2 Swagger

Abre `$URL/docs`: debe cargar la documentación con el botón **Authorize** (Bearer).

### 4.3 Rutas protegidas sin token

```bash
curl -s -w '\nHTTP %{http_code}\n' \
  "$URL/api/v1/clubs/11111111-1111-4111-8111-111111111111/courts"
```

**Esperado:** `HTTP 401` con `{"error":{"code":"unauthorized",...}}`.

### 4.4 CORS

```bash
# Origen permitido: debe responder con access-control-allow-origin.
curl -s -i -X OPTIONS "$URL/api/v1/clubs/11111111-1111-4111-8111-111111111111/courts" \
  -H "Origin: https://tennis-clubs-aca.vercel.app" \
  -H "Access-Control-Request-Method: POST" | grep -i -E '^HTTP|access-control-allow-origin'

# Origen ajeno: NO debe devolver access-control-allow-origin.
curl -s -i -X OPTIONS "$URL/api/v1/clubs/11111111-1111-4111-8111-111111111111/courts" \
  -H "Origin: https://evil.example" \
  -H "Access-Control-Request-Method: POST" | grep -i -E '^HTTP|access-control-allow-origin'
```

### 4.5 Configuración de escala y variables

```bash
gcloud run services describe tennis-api --region us-central1 \
  --format 'yaml(spec.template.metadata.annotations)'
```

**Esperado:** `autoscaling.knative.dev/maxScale: '1'` y, o bien `minScale: '0'`, o
bien que `minScale` no aparezca (el valor por defecto es 0).

Para listar las **claves** de las variables sin mostrar valores:

```bash
gcloud run services describe tennis-api --region us-central1 \
  --format 'value(spec.template.spec.containers[0].env[].name)'
```

**Esperado:** `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `CORS_ORIGINS`. Y **no**
debe existir ninguna variable con `SECRET`.

### 4.6 (Opcional) Prueba autenticada

Con un access token de un usuario de prueba, listar canchas debe devolver 200. Es
más cómodo desde el frontend (paso 5) o desde Postman (Etapa 4). No pegues tokens en
el historial compartido ni en capturas.

## 5. Conectar Vercel

1. Vercel → proyecto → **Settings → Environment Variables**.
2. Crea **`NEXT_PUBLIC_API_URL`** = la URL de Cloud Run, **sin barra final**
   (`https://tennis-api-XXXX-uc.a.run.app`). Márcala para **Production** y
   **Preview**.
3. **Vuelve a desplegar.** Las variables `NEXT_PUBLIC_` se incrustan en el JavaScript
   _al construir_: cambiarlas no afecta un despliegue ya hecho. Deployments → el
   último → **Redeploy**.
4. Prueba el **preview de la rama** `feat/api-service` (URL `…-git-feat-api-service-….vercel.app`):
   - Canchas, Tarifas y Mis reservas cargan (esto es servidor → API, no usa CORS).
   - Con la API apagada por inactividad, la primera carga tarda unos segundos y
     luego funciona.

> **Cancelar reserva en el preview no funcionará por CORS, y es lo esperado.** Ese
> botón llama a la API desde el navegador, y la API solo acepta
> `http://localhost:3000` y `https://tennis-clubs-aca.vercel.app`; el dominio del
> preview es otro. Pruébalo en producción tras el paso 6. Si necesitas probarlo
> antes, agrega temporalmente el origen del preview:
>
> ```bash
> gcloud run services update tennis-api --region us-central1 \
>   --update-env-vars "^@^CORS_ORIGINS=http://localhost:3000,https://tennis-clubs-aca.vercel.app,https://TU-PREVIEW.vercel.app"
> ```
>
> y quítalo después repitiendo el comando solo con los dos orígenes oficiales.

## 6. Unir a `main`

Solo cuando 4 y 5 estén bien: abre un _pull request_ `feat/api-service → main`,
únelo y espera el despliegue de producción de Vercel. Entonces prueba en
`https://tennis-clubs-aca.vercel.app`, incluyendo **Cancelar reserva** (aquí sí
debe pasar el CORS) y revisa en la pestaña **Network** que la petición a Cloud Run
responde con `access-control-allow-origin`.

## Problemas encontrados en el despliegue real

| # | Síntoma | Causa | Solución |
|---|---|---|---|
| 1 | El despliegue desde el código fuente (`gcloud run deploy --source ./api-service`) falló por permisos | A la **cuenta de servicio de Compute Engine** (`<número-de-proyecto>-compute@developer.gserviceaccount.com`) le faltaba el rol **`roles/run.builder`**. Es la cuenta con la que se construye y despliega desde el código fuente | `gcloud projects add-iam-policy-binding tennis-clubs-aca --member "serviceAccount:<número-de-proyecto>-compute@developer.gserviceaccount.com" --role "roles/run.builder"` (comando completo en el paso 1) y repetir el `gcloud run deploy` |

Después de conceder el rol, el mismo comando del paso 3 completó el despliegue. El
mensaje de error textual no quedó registrado en esta guía: si vuelve a aparecer,
pégalo aquí.

Otros fallos posibles que **no** ocurrieron pero conviene reconocer:

- `--allow-unauthenticated` rechazado por una política de la organización (paso 3).
- Las variables `NEXT_PUBLIC_` no surten efecto sin un nuevo _build_ (paso 5.3).
- «Cancelar reserva» falla por CORS en un _preview_ de Vercel (paso 5).

## Arranque en frío y timeout

Con `min-instances 0`, tras unos minutos sin tráfico Cloud Run apaga la instancia.
La siguiente petición espera a que arranque el contenedor, Python importe FastAPI
y se hagan las llamadas a Supabase.

- **Lo medido:** en local el proceso queda listo en ~0,5 s en un entorno limpio. En
  Cloud Run, con la instancia ya activa, `GET /health` tarda ~0,26 s desde la máquina
  de desarrollo y una corrida completa de Newman (27 peticiones) dura 4,8 s. **El
  arranque en frío real no se ha medido**: esas mediciones fueron en caliente.
  Mídelo tú (abajo) y anótalo en la [matriz de pruebas](./matriz-pruebas.md).
- **Timeout del frontend:** `API_TIMEOUT_MS` = **15 s** en
  [`lib/api/client.ts`](../lib/api/client.ts), tanto en lecturas del servidor como
  en "Cancelar reserva" del navegador. Se espera que el primer acceso tarde del
  orden de unos pocos segundos, así que hay margen. Si se agota, el usuario ve el
  aviso "No pudimos conectar con el servicio. Intenta de nuevo en unos minutos." y
  el segundo intento funciona. Una prueba unitaria impide bajarlo de 15 s.
- **Límite de Vercel:** las páginas del servidor esperan a la API, así que la
  duración máxima de las funciones de tu proyecto en Vercel debe ser **mayor de
  15 s**. No lo pude comprobar: revísalo en Vercel → Settings → Functions.
- **Antes de una demo**, caliéntala: `curl "$URL/health"` un minuto antes.

Medir el arranque en frío: espera ~15 minutos sin usar la API y ejecuta

```bash
curl -s -o /dev/null -w 'primera: %{time_total}s  HTTP %{http_code}\n' "$URL/health"
curl -s -o /dev/null -w 'segunda: %{time_total}s  HTTP %{http_code}\n' "$URL/health"
```

La primera es el arranque en frío; la segunda, la instancia caliente. Anótalas en la
matriz de pruebas.

## Logs

```bash
# Últimas 50 líneas
gcloud run services logs read tennis-api --region us-central1 --limit 50

# En vivo (puede pedir instalar el componente beta)
gcloud beta run services logs tail tennis-api --region us-central1
```

En la consola: Cloud Run → `tennis-api` → pestaña **Logs**, o **Logs Explorer** con
`resource.type="cloud_run_revision" AND resource.labels.service_name="tennis-api"`.

Los errores 500 se registran con su traza (la respuesta al cliente no la incluye).
Las peticiones no registran tokens: uvicorn no escribe cabeceras.

## Volver a desplegar

**Cambió el código:**

```bash
cd ~/tennis-clubs-aca
git pull
gcloud run deploy tennis-api --source ./api-service --region us-central1
```

Las variables de entorno y los límites de escala se conservan; solo repites flags
si quieres cambiarlos.

**Cambió solo una variable** (por ejemplo, los orígenes de CORS), sin reconstruir:

```bash
gcloud run services update tennis-api --region us-central1 \
  --update-env-vars "^@^CORS_ORIGINS=http://localhost:3000,https://tennis-clubs-aca.vercel.app"
```

**Volver a una revisión anterior:**

```bash
gcloud run revisions list --service tennis-api --region us-central1
gcloud run services update-traffic tennis-api --region us-central1 \
  --to-revisions NOMBRE-DE-LA-REVISION=100
```

## Borrar todo al terminar

Orden recomendado, de lo que cuesta a lo que no:

```bash
# 1. El servicio
gcloud run services delete tennis-api --region us-central1

# 2. Las imágenes construidas (repositorio que creó --source)
gcloud artifacts repositories delete cloud-run-source-deploy --location us-central1

# 3. El código fuente que subió Cloud Build (confirma el nombre antes de borrar)
gcloud storage ls | grep run-sources
gcloud storage rm --recursive gs://run-sources-tennis-clubs-aca-us-central1
```

**Comprueba:**

```bash
gcloud run services list --region us-central1        # sin tennis-api
gcloud artifacts repositories list --location us-central1
```

Después, en Vercel, elimina `NEXT_PUBLIC_API_URL` y vuelve a desplegar; si no, el
frontend seguirá apuntando a una URL que ya no existe (mostrará el aviso de API caída).

Para borrar **todo el proyecto** (irreversible, 30 días de espera para recuperarlo):

```bash
gcloud projects delete tennis-clubs-aca
```

## Capturas de evidencia

Las salidas de consola de las pruebas ya están guardadas en
[`evidencia/`](./evidencia/) (PyTest, `live_check.py` y Newman, local y nube). Las
capturas de pantalla de esta tabla son las que **faltan** por tomar.

Toma estas capturas, con la URL o el nombre del servicio visibles. **Tapa los
valores** de las variables aunque la publishable key no sea secreta, y nunca
captures tokens ni contraseñas.

| # | Qué capturar | Qué demuestra |
|---|---|---|
| 1 | Cloud Run → `tennis-api`: nombre, región `us-central1`, URL y estado verde | El servicio existe y está desplegado |
| 2 | Pestaña **Revisiones**/**Escalado**: mínimo 0, máximo 1 | `min-instances 0`, `max-instances 1` |
| 3 | **Variables y secretos**: solo los nombres (valores tapados) | Variables correctas; no hay `SECRET_KEY` |
| 4 | Navegador en `$URL/health` mostrando `{"status":"ok"}` y la barra de direcciones | `/health` en la nube |
| 5 | `$URL/docs` (Swagger con el botón Authorize) | Documentación servida desde Cloud Run |
| 6 | Terminal: `curl` sin token → `HTTP 401` | Autenticación obligatoria |
| 7 | Terminal: preflight CORS permitido y el de `evil.example` sin cabecera | CORS restringido a los dos orígenes |
| 8 | Terminal: tiempos de la primera y segunda petición | Arranque en frío vs. caliente |
| 9 | Logs Explorer filtrado por `tennis-api` con peticiones 200 y 401 | Logs de la API |
| 10 | Vercel → Environment Variables: nombre `NEXT_PUBLIC_API_URL` (valor opcional) | Frontend conectado a la API |
| 11 | La app en producción: Canchas cargando datos | Frontend → API en la nube |
| 12 | Pestaña Network al cancelar una reserva: petición `POST` a Cloud Run con `access-control-allow-origin` | CORS funcionando desde el navegador |
| 13 | Terminal: `gcloud run services list` vacío tras borrar | Limpieza hecha |
