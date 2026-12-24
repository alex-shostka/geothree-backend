"""API settings, read once from environment variables with the API_ prefix.

The database connection itself is not here: psycopg (libpq) reads the standard PGHOST, PGUSER,
PGPASSWORD and PGDATABASE variables on its own, the same way migrate/ and generator/ connect.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="API_")

    cors_origins: str = "http://localhost:5173"  # comma-separated
    pool_min_size: int = 1
    pool_max_size: int = 10

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
