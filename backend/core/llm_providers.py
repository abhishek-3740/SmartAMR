"""Shared LLM provider configuration, validation, retry and failover logic.

Used by both the RAG suggestion pipeline and the AMR chatbot so provider order,
key handling and failover behavior stay consistent.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from typing import Callable, Optional, TypeVar

from core.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T")

VALID_PROVIDER_GROUPS = ("groq", "google", "openrouter")


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    group: str
    base_url: str
    api_key_env: str
    model: str
    headers: dict[str, str]
    legacy_key_env: Optional[str] = None


def _env(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip()


def _provider_order() -> list[str]:
    raw = _env("LLM_PROVIDER_ORDER", "") or (settings.LLM_PROVIDER_ORDER or "")
    if not raw.strip():
        return list(VALID_PROVIDER_GROUPS)
    order = [item.strip().lower() for item in raw.split(",") if item.strip()]
    invalid = [item for item in order if item not in VALID_PROVIDER_GROUPS]
    if invalid:
        raise RuntimeError(
            "Invalid LLM_PROVIDER_ORDER entries: "
            f"{', '.join(invalid)}. Valid providers: {', '.join(VALID_PROVIDER_GROUPS)}."
        )
    return order


def _openrouter_headers() -> dict[str, str]:
    site_url = _env("OPENROUTER_SITE_URL", "") or settings.cors_origins[0]
    return {
        "HTTP-Referer": site_url,
        "X-Title": "SmartAMR",
    }


def get_all_providers() -> list[ProviderSpec]:
    """Return provider specs (including those without configured API keys)."""
    groups: dict[str, list[ProviderSpec]] = {
        "groq": [
            ProviderSpec(
                name="Groq",
                group="groq",
                base_url="https://api.groq.com/openai/v1",
                api_key_env="GROQ_API_KEY",
                model=_env("GROQ_MODEL", settings.GROQ_MODEL),
                headers={},
            )
        ],
        "google": [
            ProviderSpec(
                name="Google AI Studio",
                group="google",
                base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                api_key_env="GOOGLE_API_KEY",
                model=_env("GOOGLE_MODEL", settings.GOOGLE_MODEL),
                headers={},
                legacy_key_env="GOOGLE_AI_KEY",
            )
        ],
        "openrouter": [
            ProviderSpec(
                name="OpenRouter",
                group="openrouter",
                base_url="https://openrouter.ai/api/v1",
                api_key_env="OPENROUTER_API_KEY",
                model=_env("OPENROUTER_MODEL", settings.OPENROUTER_MODEL),
                headers=_openrouter_headers(),
            ),
        ],
    }

    ordered: list[ProviderSpec] = []
    for group in _provider_order():
        ordered.extend(groups[group])
    return ordered


def _get_api_key(provider: ProviderSpec) -> str:
    if provider.group == "google":
        key = settings.google_api_key
        env_key = _env("GOOGLE_API_KEY", _env("GOOGLE_AI_KEY", ""))
        return env_key or key
    return _env(provider.api_key_env, "")


def get_configured_providers() -> list[ProviderSpec]:
    """Providers that are part of the configured order AND have an API key."""
    configured = []
    for provider in get_all_providers():
        if _get_api_key(provider):
            configured.append(provider)
    return configured


def is_llm_configured() -> bool:
    try:
        return bool(get_configured_providers())
    except RuntimeError:
        return False


def build_chat_llm(provider: ProviderSpec, temperature: float = 0.3):
    """Instantiate a ChatOpenAI client for an OpenAI-compatible provider."""
    from langchain_openai import ChatOpenAI

    api_key = _get_api_key(provider)
    if not api_key:
        raise RuntimeError(
            f"Provider {provider.name} is not configured "
            f"({provider.api_key_env} is not set)."
        )
    timeout = float(_env("LLM_TIMEOUT_SECONDS", str(settings.LLM_TIMEOUT_SECONDS)))
    return ChatOpenAI(
        model=provider.model,
        api_key=api_key,
        base_url=provider.base_url,
        temperature=temperature,
        default_headers=provider.headers,
        max_retries=0,
        timeout=timeout,
    )


def _redact(message: str) -> str:
    """Remove configured API keys from an error message before logging."""
    redacted = message
    for env_name in (
        "GROQ_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_AI_KEY",
        "OPENROUTER_API_KEY",
        "HUGGINGFACEHUB_API_TOKEN",
    ):
        secret = _env(env_name, "")
        if secret:
            redacted = redacted.replace(secret, "***")
    return redacted


def _is_rate_limit_error(exc: Exception) -> bool:
    status_code = getattr(exc, "status_code", None)
    if status_code is None:
        response = getattr(exc, "response", None)
        status_code = getattr(response, "status_code", None)
    if status_code == 429:
        return True

    text = str(exc).lower()
    return any(
        token in text
        for token in (
            "429",
            "rate limit",
            "ratelimit",
            "too many requests",
            "resource_exhausted",
            "quota exceeded",
        )
    )


def _format_failure_summary(failures: list[str]) -> str:
    return "; ".join(failures) if failures else "unknown error"


def invoke_with_failover(
    call_fn: Callable[[object], T],
    *,
    temperature: float = 0.3,
    purpose: str = "LLM",
) -> T:
    """Run ``call_fn(llm)`` with bounded retries on rate limits and failover.

    Providers are attempted in the configured order. Rate-limit errors retry
    up to ``LLM_MAX_RETRIES``; other errors immediately move to the next
    configured provider. Raises a clear ``RuntimeError`` if all fail.
    """
    providers = get_configured_providers()
    if not providers:
        raise RuntimeError(
            "No LLM provider available. Configure at least one of "
            "GROQ_API_KEY, GOOGLE_API_KEY (or legacy GOOGLE_AI_KEY), "
            "or OPENROUTER_API_KEY."
        )

    max_retries = int(_env("LLM_MAX_RETRIES", str(settings.LLM_MAX_RETRIES)))
    max_retries = max(1, min(max_retries, 10))
    try:
        retry_delay = float(_env("LLM_RETRY_DELAY", str(settings.LLM_RETRY_DELAY)))
    except ValueError:
        retry_delay = settings.LLM_RETRY_DELAY
    retry_delay = max(0.0, retry_delay)

    failures: list[str] = []

    for provider in providers:
        for attempt in range(1, max_retries + 1):
            try:
                logger.info(
                    "[%s] Trying %s (model=%s, attempt=%d/%d)",
                    purpose,
                    provider.name,
                    provider.model,
                    attempt,
                    max_retries,
                )
                llm = build_chat_llm(provider, temperature=temperature)
                result = call_fn(llm)
                logger.info("[%s] Success with %s", purpose, provider.name)
                return result
            except Exception as exc:  # provider SDK raises various error types
                safe_error = _redact(str(exc))
                if _is_rate_limit_error(exc):
                    failures.append(f"{provider.name}: rate limited")
                    if attempt < max_retries:
                        logger.warning(
                            "[%s] Rate limited on %s (attempt %d/%d); retrying in %.1fs",
                            purpose,
                            provider.name,
                            attempt,
                            max_retries,
                            retry_delay,
                        )
                        if retry_delay:
                            time.sleep(retry_delay)
                        continue
                    logger.error(
                        "[%s] Rate limit retries exhausted for %s: %s",
                        purpose,
                        provider.name,
                        safe_error,
                    )
                else:
                    failures.append(f"{provider.name}: {safe_error}")
                    logger.error(
                        "[%s] Provider %s failed: %s",
                        purpose,
                        provider.name,
                        safe_error,
                    )
                break

    raise RuntimeError(
        f"{purpose} failed on all configured LLM providers: "
        f"{_format_failure_summary(failures)}"
    )
