"""Runtime configuration. Secrets come from environment variables only."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- core ---
    environment: str = "development"
    app_name: str = "AUTONOMOUS AI EMPIRE"
    company_name: str = "Empire Digital Organization"
    company_domain: str = "example.com"
    secret_key: str = "change-me-in-production"
    access_token_ttl_minutes: int = 720
    data_dir: str = "./data"

    # --- database / queue ---
    database_url: str = "sqlite:///./data/empire.db"
    redis_url: str = "redis://redis:6379/0"
    qdrant_url: str = "http://qdrant:6333"

    # --- owner ---
    owner_telegram_id: int = 0
    owner_email: str = "owner@example.com"
    owner_password: str = ""
    owner_display_name: str = "Owner"

    # --- telegram ---
    telegram_bot_token: str = ""
    telegram_polling: bool = True
    telegram_webhook_secret: str = ""
    public_base_url: str = "http://localhost:3000"
    cors_origins: str = "http://localhost:3000,http://localhost:8000"

    # --- AI providers ---
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    ai_default_model: str = "gpt-4o-mini"
    ai_fallback_chain: str = "gpt-4o-mini,claude-3-5-haiku-20241022,gemini-1.5-flash"
    ai_monthly_budget_usd: float = 50.0
    ai_max_cost_per_task_usd: float = 0.50
    ai_request_timeout_seconds: int = 60

    # --- research ---
    tavily_api_key: str = ""
    google_cse_api_key: str = ""
    google_cse_cx: str = ""
    serpapi_api_key: str = ""
    research_max_sources: int = 8
    research_read_pages: bool = True
    research_user_agent: str = "AutonomousAIEmpireBot/2.0 (+contact: owner)"

    # --- payments ---
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_publishable_key: str = ""
    paypal_client_id: str = ""
    paypal_client_secret: str = ""
    paypal_mode: str = "sandbox"
    payment_currency: str = "USD"
    payment_fee_pct: float = 2.9
    payment_fee_fixed_cents: int = 30

    # --- money policy (all amounts in cents) ---
    opening_balance_cents: int = 0
    monthly_infrastructure_cents: int = 0
    tax_rate_pct: float = 0.0
    min_reserve_cents: int = 5000
    auto_spend_limit_cents: int = 1000
    auto_spend_enabled: bool = False

    # --- profit policy (owner must approve; defaults are a starting proposal) ---
    profit_owner_pct: float = 40.0
    profit_reserve_pct: float = 20.0
    profit_reinvest_pct: float = 30.0
    profit_innovation_pct: float = 10.0

    # --- autonomous lifecycle ---
    autonomous_enabled: bool = True
    daily_loop_hour_utc: int = 6
    weekly_loop_weekday_utc: int = 0
    monthly_loop_day_utc: int = 1
    max_tasks_per_cycle: int = 12
    max_task_attempts: int = 3
    circuit_breaker_threshold: int = 5
    circuit_breaker_cooldown_seconds: int = 600

    # --- sandbox for developer agent ---
    sandbox_root: str = "./data/sandbox"
    sandbox_allow_network: bool = False

    # --- private browser per agent ---
    browser_enabled: bool = True
    browser_headless: bool = True
    browser_timeout_seconds: int = 30
    # Comma-separated domains approved for agent signup. Empty means every new
    # site needs owner approval through an owner request.
    browser_allowed_domains: str = ""
    browser_user_agent: str = "Mozilla/5.0 (compatible; AutonomousAIEmpireBot/2.0)"

    # --- optional observability ---
    otel_endpoint: str = ""
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = ""
    temporal_address: str = ""

    @property
    def data_path(self) -> Path:
        path = Path(self.data_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def ai_enabled(self) -> bool:
        return bool(self.openai_api_key or self.anthropic_api_key or self.gemini_api_key)

    @property
    def research_enabled(self) -> bool:
        return bool(
            self.tavily_api_key or (self.google_cse_api_key and self.google_cse_cx) or self.serpapi_api_key
        )

    @property
    def fallback_models(self) -> list[str]:
        return [m.strip() for m in self.ai_fallback_chain.split(",") if m.strip()]

    @property
    def owner_handles(self) -> list[str]:
        return [
            f"ceo@{self.company_domain}",
            f"research@{self.company_domain}",
            f"development@{self.company_domain}",
            f"sales@{self.company_domain}",
            f"finance@{self.company_domain}",
            f"support@{self.company_domain}",
        ]


@lru_cache
def get_settings() -> Settings:
    return Settings()
