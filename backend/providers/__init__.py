"""Pick the provider named in .env (LLM_PROVIDER = auto / offline / anthropic)."""
import logging
import os
from typing import Optional

from .. import config
from .base import SERVICE_OFF_HI, Provider, ProviderError

log = logging.getLogger(__name__)


def get_provider(name: Optional[str] = None) -> Provider:
    name = (name or config.LLM_PROVIDER).lower()
    if name == "auto":
        # Only an explicit key switches to Claude automatically. With `ant auth login`
        # instead of a key, set LLM_PROVIDER=anthropic in .env.
        name = "anthropic" if os.getenv("ANTHROPIC_API_KEY") else "offline"
    if name == "offline":
        from .offline import OfflineProvider

        return OfflineProvider()
    if name == "anthropic":
        from .anthropic_llm import AnthropicProvider

        return AnthropicProvider()
    # A setting only the team can fix: the English hint goes to the server log, the citizen
    # (HTTP 502 from main.py) gets simple Hindi with no setting names.
    log.warning("Unknown provider %r (LLM_PROVIDER in .env, or --provider). Use auto, offline or anthropic.", name)
    raise ProviderError(SERVICE_OFF_HI)


def provider_model(provider: Provider) -> Optional[str]:
    model = getattr(provider, "model", None)
    return model or (config.LLM_MODEL if provider.name == "anthropic" else None)


__all__ = ["Provider", "ProviderError", "get_provider", "provider_model"]
