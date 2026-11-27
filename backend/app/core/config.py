from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_AUTH_SECRET = "dev-only-secret-change-me"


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

    # Phase 8: preview sign-in. The demo account mirrors the login page; AUTH_SECRET signs
    # session tokens and must be set to a long random value anywhere but local development.
    auth_secret: str = DEV_AUTH_SECRET
    auth_token_ttl_seconds: int = 12 * 3600
    web_search_enabled: bool = True
    web_search_region: str = "us-en"
    web_search_timeout_seconds: int = 10
    demo_login_email: str = "guestlocal@gmail.com"
    demo_login_password: str = "guest1234"
    demo_arwa_email: str = "arwa@gmail.com"
    demo_arwa_password: str = "arwa1234"
    # How long a prepared cart change can be approved before it expires.
    cart_action_ttl_seconds: int = 600

    @model_validator(mode="after")
    def _require_real_secret_outside_development(self) -> "Settings":
        if self.app_env.lower() not in {"development", "dev", "test"} and (
            self.auth_secret == DEV_AUTH_SECRET or len(self.auth_secret) < 32
        ):
            raise ValueError("AUTH_SECRET must be a random value of 32+ characters")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
