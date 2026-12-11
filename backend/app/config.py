"""Configuration lue depuis les variables d'environnement (ou backend/.env)."""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Connexion avec le rôle fridgewise_api (jamais le superutilisateur postgres) :
    # ce rôle n'a aucun droit direct sur les tables, tout passe par la RLS.
    database_url: str = Field(min_length=10)
    db_pool_max_size: int = Field(default=10, ge=1, le=50)

    # Jetons d'accès (JWT HS256)
    jwt_secret: SecretStr = Field(min_length=32)
    access_token_minutes: int = Field(default=60, ge=1, le=24 * 60)
    refresh_token_days: int = Field(default=14, ge=1, le=90)

    # Fuseau horaire utilisé pour "aujourd'hui" (calcul des péremptions)
    app_timezone: str = "America/Toronto"
    # Délai (jours) sous lequel un aliment est considéré "bientôt périmé"
    expiring_soon_days: int = Field(default=3, ge=0, le=30)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
