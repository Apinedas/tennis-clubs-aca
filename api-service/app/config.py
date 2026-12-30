from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_ORIGINS = "http://localhost:3000,https://tennis-clubs-aca.vercel.app"


class Settings(BaseSettings):
    """Configuración por variables de entorno.

    No existe ningún campo para la secret key de Supabase: la API solo usa la
    publishable key, así que RLS siempre se aplica con el token del usuario.
    `extra="ignore"` hace que una SUPABASE_SECRET_KEY presente en el entorno
    o en .env no se cargue.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    supabase_url: str
    supabase_publishable_key: str
    cors_origins: str = DEFAULT_ORIGINS
    supabase_timeout_seconds: float = 10.0

    @field_validator("supabase_url")
    @classmethod
    def _strip_slash(cls, v: str) -> str:
        return v.strip().rstrip("/")

    @field_validator("cors_origins")
    @classmethod
    def _no_wildcard(cls, v: str) -> str:
        if "*" in v:
            raise ValueError("CORS_ORIGINS no admite comodines")
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
