"""Application configuration and model pricing loader."""

import os
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Literal, Optional

import yaml
from pydantic import BaseModel, Field, model_validator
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

    app_mode: Literal["local", "demo"] = Field(default="local", alias="APP_MODE")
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
    demo_data_dir: Optional[str] = Field(default=None, alias="PROMPTSTUDIO_DEMO_DATA_DIR")
    cors_origins_csv: str = Field(default="", alias="PROMPTSTUDIO_CORS_ORIGINS")

    @model_validator(mode="after")
    def _apply_demo_mode_defaults(self) -> "Settings":
        if self.app_mode == "demo":
            # Enforce zero API keys, zero model calls, and 0.0.0.0:$PORT in demo mode
            self.gemini_api_key = None
            self.enable_fake_provider = False
            if "PROMPTSTUDIO_HOST" not in os.environ and self.host == "127.0.0.1":
                self.host = "0.0.0.0"
            env_port = os.environ.get("PORT")
            if env_port and env_port.isdigit() and "PROMPTSTUDIO_PORT" not in os.environ:
                self.port = int(env_port)
        return self

    @property
    def is_demo(self) -> bool:
        return self.app_mode == "demo"

    @property
    def configured_models(self) -> List[str]:
        return [m.strip() for m in self.models_csv.split(",") if m.strip()]

    @property
    def resolved_db_path(self) -> Path:
        p = Path(self.db_path)
        return p if p.is_absolute() else (PROJECT_ROOT / p)

    @property
    def resolved_demo_data_dir(self) -> Path:
        if self.demo_data_dir:
            p = Path(self.demo_data_dir)
            return p if p.is_absolute() else (PROJECT_ROOT / p)
        repo_candidate = PROJECT_ROOT.parent / "demo_data"
        pkg_candidate = PROJECT_ROOT / "demo_data"
        return repo_candidate if repo_candidate.exists() else pkg_candidate

    @property
    def allowed_origins(self) -> List[str]:
        origins = [
            f"http://127.0.0.1:{self.port}",
            f"http://localhost:{self.port}",
        ]
        render_url = os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
        if render_url:
            origins.append(render_url)
        for item in self.cors_origins_csv.split(","):
            clean = item.strip().rstrip("/")
            if clean and clean not in origins:
                origins.append(clean)
        return origins

    @property
    def has_gemini_key(self) -> bool:
        if self.is_demo:
            return False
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
