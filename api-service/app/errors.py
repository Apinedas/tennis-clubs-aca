import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("api")


class ApiError(Exception):
    status_code = 500
    code = "internal_error"
    default_message = "Error interno del servidor."

    def __init__(self, message: str | None = None, details: Any = None):
        self.message = message or self.default_message
        self.details = details
        super().__init__(self.message)


class BadRequest(ApiError):
    status_code = 400
    code = "validation_error"
    default_message = "La solicitud no es válida."


class Unauthorized(ApiError):
    status_code = 401
    code = "unauthorized"
    default_message = "Falta el token o no es válido."


class Forbidden(ApiError):
    status_code = 403
    code = "forbidden"
    default_message = "No tienes permiso para esta operación."


class NotFound(ApiError):
    status_code = 404
    code = "not_found"
    default_message = "El recurso no existe."


class Conflict(ApiError):
    status_code = 409
    code = "conflict"
    default_message = "La operación entra en conflicto con el estado actual."


class ServiceUnavailable(ApiError):
    status_code = 503
    code = "service_unavailable"
    default_message = "El servicio de datos no está disponible. Intenta de nuevo."


def error_body(code: str, message: str, details: Any = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details}}


def _json(status: int, code: str, message: str, details: Any = None, headers=None):
    return JSONResponse(status_code=status, content=error_body(code, message, details), headers=headers)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        return _json(exc.status_code, exc.code, exc.message, exc.details, headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        # Solo campo y mensaje: nunca el valor recibido ni el contexto interno.
        details = []
        for err in exc.errors():
            loc = [str(p) for p in err.get("loc", ())]
            field = ".".join(loc[1:]) if len(loc) > 1 else (loc[0] if loc else "")
            msg = str(err.get("msg", "Valor inválido")).removeprefix("Value error, ")
            details.append({"field": field, "message": msg})
        return _json(400, "validation_error", BadRequest.default_message, details)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        if exc.status_code == 404:
            return _json(404, "not_found", "La ruta no existe.")
        if exc.status_code == 405:
            return _json(405, "method_not_allowed", "Método no permitido.")
        return _json(exc.status_code, "http_error", "Solicitud no válida.")

    # Los errores no controlados se atrapan en un middleware (no con
    # exception_handler(Exception)): Starlette responde el 500 pero RELANZA la
    # excepción, y uvicorn cierra la conexión keep-alive, lo que hace fallar
    # (ReadError) la siguiente petición de un cliente que la reutiliza.
    @app.middleware("http")
    async def _catch_unhandled(request: Request, call_next):
        try:
            return await call_next(request)
        except Exception as exc:
            logger.exception("Error no controlado", exc_info=exc)
            return _json(500, "internal_error", ApiError.default_message)
