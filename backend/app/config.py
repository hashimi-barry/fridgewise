"""Configuration lue depuis les variables d'environnement (ou backend/.env)."""

from functools import lru_cache

from pydantic import Field, HttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Supabase : Project Settings > API. La clé "anon" (publishable) suffit :
    # le backend agit toujours AVEC le jeton de l'utilisateur, donc la RLS s'applique.
    # Ne jamais mettre la clé service_role ici.
    supabase_url: HttpUrl
    supabase_anon_key: str = Field(min_length=20)

    # Fuseau horaire utilisé pour "aujourd'hui" (calcul des péremptions)
    app_timezone: str = "America/Toronto"

    # Délai (jours) sous lequel un aliment est considéré "bientôt périmé"
    expiring_soon_days: int = Field(default=3, ge=0, le=30)

    http_timeout_seconds: float = 10.0

    @property
    def supabase_base(self) -> str:
        return str(self.supabase_url).rstrip("/")


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
