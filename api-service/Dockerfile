# Imagen de la API para Cloud Run. Solo copia app/ y requirements.txt: pruebas,
# scripts y cualquier .env quedan fuera (ver .dockerignore).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

# Usuario sin privilegios: el proceso no corre como root.
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

# Dependencias primero: la capa se reutiliza mientras requirements.txt no cambie.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app

USER app

# Cloud Run inyecta PORT (8080 por defecto); en local se puede cambiar con -e PORT=...
# Forma `sh -c` para que ${PORT} se expanda; `exec` hace que uvicorn reciba SIGTERM.
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
