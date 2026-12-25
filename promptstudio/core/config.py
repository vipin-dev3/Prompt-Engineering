"""Application configuration and model pricing loader."""

from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class ModelPricing(BaseModel):
    display_name: str
    input_per_1m: float
    output_per_1m: float
    cached_input_per_1m: Optional[float] = None
    notes: str = ""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: Optional[str] = Field(default=None, alias="GEMINI_API_KEY")
    default_model: str = Field(default="gemini-3.8-flash", alias="PROMPTSTUDIO_DEFAULT_MODEL")
    models_csv: str = Field(
        default="gemini-3.8-flash,gemini-3.5-flash-lite,gemini-4-hydrogen,gemini-4-neon,gemini-4-carbon,gemini-3.1-pro-preview",
        alias="PROMPTSTUDIO_MODELS",
    )
    host: str = Field(default="127.0.0.1", alias="PROMPTSTUDIO_HOST")
    port: int = Field(default=8110, alias="PROMPTSTUDIO_PORT")
    max_concurrency: int = Field(default=4, alias="PROMPTSTUDIO_MAX_CONCURRENCY")
    max_cost_usd: float = Field(default=0.50, alias="PROMPTSTUDIO_MAX_COST_USD")
    request_timeout_s: float = Field(default=60.0, alias="PROMPTSTUDIO_REQUEST_TIMEOUT_S")
    db_path: str = Field(default="data/promptstudio.db", alias="PROMPTSTUDIO_DB_PATH")
    enable_fake_provider: bool = Field(default=False, alias="PROMPTSTUDIO_ENABLE_FAKE_PROVIDER")

    @property
    def configured_models(self) -> List[str]:
        return [m.strip() for m in self.models_csv.split(",") if m.strip()]

    @property
    def resolved_db_path(self) -> Path:
        p = Path(self.db_path)
        return p if p.is_absolute() else (PROJECT_ROOT / p)

    @property
    def has_gemini_key(self) -> bool:
        return bool(self.gemini_api_key and self.gemini_api_key.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


@lru_cache(maxsize=1)
def load_pricing(pricing_path: Optional[Path] = None) -> Dict[str, ModelPricing]:
    path = pricing_path or (PROJECT_ROOT / "config" / "pricing.yaml")
    if not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    models = raw.get("models", {})
    return {model_id: ModelPricing(**spec) for model_id, spec in models.items()}


def compute_cost_usd(
    model_id: str,
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    cached_tokens: Optional[int] = 0,
    pricing_map: Optional[Dict[str, ModelPricing]] = None,
) -> Optional[float]:
    """Compute USD cost from measured token counts and config/pricing.yaml.

    Returns None when pricing or token counts are unavailable (rendered as 'unknown').
    """
    if input_tokens is None or output_tokens is None:
        return None
    pricing = (pricing_map if pricing_map is not None else load_pricing()).get(model_id)
    if pricing is None:
        return None
    cached = max(0, cached_tokens or 0)
    non_cached_input = max(0, input_tokens - cached)
    cached_rate = (
        pricing.cached_input_per_1m if pricing.cached_input_per_1m is not None else pricing.input_per_1m
    )
    cost = (
        (non_cached_input / 1_000_000.0) * pricing.input_per_1m
        + (cached / 1_000_000.0) * cached_rate
        + (output_tokens / 1_000_000.0) * pricing.output_per_1m
    )
    return round(cost, 8)
