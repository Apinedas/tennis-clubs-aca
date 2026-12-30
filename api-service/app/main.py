from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .errors import register_error_handlers
from .routers import bookings, courts, health, rates


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.http = httpx.AsyncClient(timeout=settings.supabase_timeout_seconds)
        yield
        await app.state.http.aclose()

    app = FastAPI(
        title="Academia de Tenis — API",
        version="1.0.0",
        description=(
            "API REST desacoplada para canchas, tarifas y reservas propias. "
            "Valida el token contra Supabase Auth y lo reenvía a PostgREST, "
            "por lo que RLS sigue activo. Usa **Authorize** con el access token."
        ),
        lifespan=lifespan,
    )

    # Orden: register_error_handlers añade el middleware de 500 PRIMERO (queda
    # dentro de CORS), así el 500 también lleva las cabeceras CORS.
    register_error_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        allow_credentials=False,  # el token va en el header, no en cookies
    )

    app.include_router(health.router)
    app.include_router(courts.router)
    app.include_router(rates.router)
    app.include_router(bookings.router)
    return app


app = create_app()
