"""Health and configuration metadata endpoints (no secrets exposed)."""

from fastapi import APIRouter, Depends

from promptstudio.core.config import Settings, get_settings, load_pricing

router = APIRouter(tags=["health"])


def _build_health_payload(settings: Settings) -> dict:
    pricing = load_pricing()
    pricing_summary = {
        model_id: {
            "display_name": p.display_name,
            "input_per_1m": p.input_per_1m,
            "output_per_1m": p.output_per_1m,
            "cached_input_per_1m": p.cached_input_per_1m,
            "notes": p.notes,
        }
        for model_id, p in pricing.items()
    }
    return {
        "status": "ok",
        "app_mode": settings.app_mode,
        "is_demo": settings.is_demo,
        "has_gemini_key": settings.has_gemini_key,
        "default_model": settings.default_model,
        "configured_models": settings.configured_models,
        "fake_provider_enabled": False if settings.is_demo else settings.enable_fake_provider,
        "max_cost_usd": settings.max_cost_usd,
        "max_concurrency": settings.max_concurrency,
        "pricing": pricing_summary,
    }


@router.get("/health")
async def root_health(settings: Settings = Depends(get_settings)) -> dict:
    return {"status": "ok", "app_mode": settings.app_mode, "is_demo": settings.is_demo}


@router.get("/api/health")
async def health(settings: Settings = Depends(get_settings)) -> dict:
    return _build_health_payload(settings)
