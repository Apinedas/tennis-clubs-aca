from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .errors import Unauthorized
from .supabase import AuthUser, Supabase, get_supabase

# auto_error=False: el 401 lo damos nosotros, con el formato único de errores.
bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="BearerAuth",
    description="Access token de Supabase Auth (JWT del usuario).",
)


async def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    sb: Supabase = Depends(get_supabase),
) -> AuthUser:
    if credentials is None or not credentials.credentials.strip():
        raise Unauthorized("Falta el token de autenticación.")
    token = credentials.credentials.strip()
    user_id = await sb.get_user_id(token)
    return AuthUser(id=user_id, token=token)
