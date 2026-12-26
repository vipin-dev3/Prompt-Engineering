"""Provider registry resolving configured providers safely."""

from typing import Optional

from promptstudio.core.config import Settings, get_settings
from promptstudio.providers.base import ModelProvider, ProviderConfigError
from promptstudio.providers.fake import FakeProvider
from promptstudio.providers.gemini import GeminiProvider


def get_provider(
    provider_name: Optional[str] = None,
    settings: Optional[Settings] = None,
) -> ModelProvider:
    cfg = settings or get_settings()
    if cfg.is_demo:
        raise ProviderConfigError(
            "Model execution is disabled in public demo mode. Run locally to try this with your own key."
        )
    chosen = (provider_name or "gemini").strip().lower()

    if chosen == "fake":
        if not cfg.enable_fake_provider:
            raise ProviderConfigError(
                "FakeProvider is disabled. Set PROMPTSTUDIO_ENABLE_FAKE_PROVIDER=true only for offline testing."
            )
        return FakeProvider()

    if chosen == "gemini":
        return GeminiProvider(api_key=cfg.gemini_api_key)

    raise ProviderConfigError(f"Unsupported provider '{chosen}'.")
