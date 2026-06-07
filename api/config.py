"""Settings (env) and the editable model registry (config/models.yaml)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_YAML = BASE_DIR / "config" / "models.yaml"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Provider keys (blank => provider is config-only, not live)
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    gemini_api_key: str = ""

    # Gateway client auth
    gateway_api_keys: str = "demo-key-123"

    # Datastores
    database_url: str = "postgresql://postgres:postgres@localhost:5432/llmgateway"
    redis_url: str = ""

    # Tunables
    rate_limit_per_min: int = 100
    cache_ttl_seconds: int = 300
    mock_mode: bool = False

    @property
    def api_keys(self) -> set[str]:
        return {k.strip() for k in self.gateway_api_keys.split(",") if k.strip()}

    def key_for_env(self, env_name: str | None) -> str:
        """Return the configured value of a provider's env key (e.g. ANTHROPIC_API_KEY)."""
        if not env_name:
            return ""
        return getattr(self, env_name.lower(), "") or ""


class ModelRegistry:
    """Loads config/models.yaml and answers model -> provider questions."""

    def __init__(self, path: Path = MODELS_YAML):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        self.providers: dict = data.get("providers", {})
        self._model_to_provider: dict[str, str] = {}
        for provider, cfg in self.providers.items():
            for model in (cfg or {}).get("models", []) or []:
                self._model_to_provider[model] = provider

    def provider_for(self, model: str) -> str | None:
        return self._model_to_provider.get(model)

    def is_allowed(self, model: str) -> bool:
        return model in self._model_to_provider

    def all_models(self) -> list[str]:
        return list(self._model_to_provider.keys())

    def env_key_for(self, provider: str) -> str | None:
        return (self.providers.get(provider) or {}).get("env_key")

    def live_providers(self, settings: Settings) -> list[str]:
        """Providers that can actually serve traffic (mock, or env key present)."""
        live = []
        for provider in self.providers:
            if provider == "mock" or settings.key_for_env(self.env_key_for(provider)):
                live.append(provider)
        return live


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def get_registry() -> ModelRegistry:
    return ModelRegistry()
