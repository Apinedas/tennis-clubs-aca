"""Cliente mínimo de Supabase (Auth + PostgREST) sobre httpx.

Siempre se envía la publishable key en `apikey` y el token del usuario en
`Authorization`, de modo que PostgREST ejecuta cada consulta como ese usuario
y RLS sigue activo. Aquí no existe ninguna ruta para usar la secret key.
"""

import logging
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import Depends, Request

from .config import Settings, get_settings
from .errors import (
    ApiError,
    BadRequest,
    Conflict,
    Forbidden,
    NotFound,
    ServiceUnavailable,
    Unauthorized,
)

logger = logging.getLogger("api")

BAD_REQUEST_CODES = {"23514", "23502", "22P02"}  # check, not null, texto inválido


def map_postgrest_error(status: int, body: Any, method: str) -> ApiError:
    """Traduce un error de PostgREST/Postgres. Nunca copia su mensaje al cliente."""
    code = str(body.get("code", "")) if isinstance(body, dict) else ""

    if code == "23505":
        return Conflict("Ya existe un registro con esos datos.")
    if code == "23503":
        if method == "DELETE":
            return Conflict("No se puede eliminar: tiene registros asociados.")
        return BadRequest("Referencia inválida: algún identificador no existe en este club.")
    if code in BAD_REQUEST_CODES:
        return BadRequest("Algún dato no cumple las reglas del esquema.")
    if code == "42501" or status == 403:
        return Forbidden()
    if code == "28000" or code in {"PGRST301", "PGRST302", "PGRST303"} or status == 401:
        return Unauthorized("El token expiró o no es válido.")
    if code == "P0002":
        return NotFound()
    if status in {502, 503, 504}:
        return ServiceUnavailable()

    logger.error("Error inesperado de PostgREST: status=%s body=%s", status, body)
    return ApiError()


class Supabase:
    def __init__(self, http: httpx.AsyncClient, url: str, publishable_key: str):
        self.http = http
        self.url = url
        self._key = publishable_key

    def _headers(self, token: str, prefer: str | None = None) -> dict[str, str]:
        headers = {"apikey": self._key, "Authorization": f"Bearer {token}"}
        if prefer:
            headers["Prefer"] = prefer
        return headers

    async def _send(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            return await self.http.request(method, f"{self.url}{path}", **kwargs)
        except httpx.HTTPError as exc:  # timeout, conexión caída, DNS...
            logger.warning("Supabase no respondió: %s", type(exc).__name__)
            raise ServiceUnavailable() from exc

    async def get_user_id(self, token: str) -> str:
        """Valida el token contra Supabase Auth y devuelve el id del usuario."""
        resp = await self._send("GET", "/auth/v1/user", headers=self._headers(token))
        if resp.status_code == 200:
            try:
                return str(resp.json()["id"])
            except (ValueError, KeyError, TypeError):
                raise ServiceUnavailable() from None
        if resp.status_code in {400, 401, 403}:
            raise Unauthorized()
        logger.error("Auth respondió %s", resp.status_code)
        raise ServiceUnavailable()

    async def _handle(self, resp: httpx.Response, method: str) -> Any:
        if resp.status_code >= 400:
            try:
                body = resp.json()
            except ValueError:
                body = None
            raise map_postgrest_error(resp.status_code, body, method)
        if not resp.content:
            return None
        return resp.json()

    async def rest(
        self,
        method: str,
        table: str,
        token: str,
        *,
        params: dict[str, str] | None = None,
        json: Any = None,
        returning: bool = False,
    ) -> Any:
        resp = await self._send(
            method,
            f"/rest/v1/{table}",
            headers=self._headers(token, "return=representation" if returning else None),
            params=params,
            json=json,
        )
        return await self._handle(resp, method)

    async def rpc(self, fn: str, token: str, args: dict[str, Any]) -> Any:
        resp = await self._send(
            "POST", f"/rest/v1/rpc/{fn}", headers=self._headers(token), json=args
        )
        return await self._handle(resp, "POST")

    async def explain_empty_write(self, table: str, row_id: str, club_id: str, token: str):
        """Un UPDATE/DELETE bajo RLS que no afecta filas no da error. Si la fila
        es visible para el usuario, fue RLS (403); si no, no existe (404)."""
        rows = await self.rest(
            "GET",
            table,
            token,
            params={"select": "id", "id": f"eq.{row_id}", "club_id": f"eq.{club_id}", "limit": "1"},
        )
        if rows:
            raise Forbidden()
        raise NotFound()


async def get_http_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.http


async def get_supabase(
    settings: Settings = Depends(get_settings),
    http: httpx.AsyncClient = Depends(get_http_client),
) -> Supabase:
    return Supabase(http, settings.supabase_url, settings.supabase_publishable_key)


@dataclass
class AuthUser:
    id: str
    token: str
