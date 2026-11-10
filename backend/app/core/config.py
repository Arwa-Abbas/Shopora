from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    app_name: str = "Shopora"
    app_env: str = "development"
    database_url: str = "postgresql+psycopg://shopora:shopora_dev@localhost:5432/shopora"
    cors_origins: str = "http://localhost:3000"

    # Agent LLM provider. Leave llm_provider as "none" to run the workflow on its
    # deterministic fallback path, with no network calls and no API key.
    llm_provider: str = "none"
    llm_model: str = ""
    llm_api_key: str = ""
    llm_timeout_seconds: float = 30.0
    # Models tried in order when the primary llm_model is unavailable for the
    # key/endpoint. Comma-separated; blank uses the provider's built-in 2.5 chain.
    llm_fallback_models: str = "gemini-2.5-flash,gemini-2.5-flash-lite,gemini-2.0-flash"

    # Maximum catalog candidates an agent may retrieve per turn.
    agent_max_results: int = 8


@lru_cache
def get_settings() -> Settings:
    return Settings()
