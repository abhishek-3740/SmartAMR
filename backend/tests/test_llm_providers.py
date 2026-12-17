"""Unit tests for LLM provider ordering, retries, failover and secret redaction."""

from types import SimpleNamespace

import pytest

import core.llm_providers as lp


@pytest.fixture(autouse=True)
def clean_llm_env(monkeypatch):
    for name in (
        "GROQ_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_AI_KEY",
        "OPENROUTER_API_KEY",
        "LLM_PROVIDER_ORDER",
        "GROQ_MODEL",
        "GOOGLE_MODEL",
        "OPENROUTER_MODEL",
        "LLM_MAX_RETRIES",
        "LLM_RETRY_DELAY",
        "LLM_TIMEOUT_SECONDS",
        "OPENROUTER_SITE_URL",
        "HUGGINGFACEHUB_API_TOKEN",
    ):
        monkeypatch.delenv(name, raising=False)


class TestProviderConfiguration:
    def test_default_provider_order_and_models(self):
        providers = lp.get_all_providers()
        assert [p.name for p in providers] == ["Groq", "Google AI Studio", "OpenRouter"]
        assert [p.group for p in providers] == ["groq", "google", "openrouter"]
        assert providers[0].base_url == "https://api.groq.com/openai/v1"
        assert providers[0].model == "openai/gpt-oss-120b"
        assert providers[1].base_url == "https://generativelanguage.googleapis.com/v1beta/openai/"
        assert providers[1].model == "gemini-3.1-flash-lite"
        assert providers[2].base_url == "https://openrouter.ai/api/v1"
        assert providers[2].model == "openrouter/free"
        assert providers[2].headers["X-Title"] == "SmartAMR"
        assert providers[2].headers["HTTP-Referer"] == "http://localhost:5173"

    def test_provider_order_env_override(self, monkeypatch):
        monkeypatch.setenv("LLM_PROVIDER_ORDER", " openrouter , groq ")
        assert [p.name for p in lp.get_all_providers()] == ["OpenRouter", "Groq"]

    def test_invalid_provider_order_raises(self, monkeypatch):
        monkeypatch.setenv("LLM_PROVIDER_ORDER", "groq,not-a-provider")
        with pytest.raises(RuntimeError, match="Invalid LLM_PROVIDER_ORDER"):
            lp.get_all_providers()
        assert lp.is_llm_configured() is False

    def test_model_and_site_url_env_overrides(self, monkeypatch):
        monkeypatch.setenv("GROQ_MODEL", "custom-groq-model")
        monkeypatch.setenv("GOOGLE_MODEL", "custom-google-model")
        monkeypatch.setenv("OPENROUTER_MODEL", "custom-openrouter-model")
        monkeypatch.setenv("OPENROUTER_SITE_URL", "https://smartamr.example.org")
        providers = {p.group: p for p in lp.get_all_providers()}
        assert providers["groq"].model == "custom-groq-model"
        assert providers["google"].model == "custom-google-model"
        assert providers["openrouter"].model == "custom-openrouter-model"
        assert (
            providers["openrouter"].headers["HTTP-Referer"]
            == "https://smartamr.example.org"
        )

    def test_no_keys_means_not_configured(self):
        assert lp.get_configured_providers() == []
        assert lp.is_llm_configured() is False

    def test_configured_providers_follow_order_and_require_keys(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
        monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
        assert [p.name for p in lp.get_configured_providers()] == ["Groq", "OpenRouter"]
        assert lp.is_llm_configured() is True

        monkeypatch.setenv("LLM_PROVIDER_ORDER", "openrouter,groq")
        assert [p.name for p in lp.get_configured_providers()] == ["OpenRouter", "Groq"]

        monkeypatch.setenv("LLM_PROVIDER_ORDER", "google")
        assert lp.get_configured_providers() == []
        assert lp.is_llm_configured() is False

    def test_google_legacy_key_is_accepted_and_new_key_takes_priority(self, monkeypatch):
        monkeypatch.setenv("GOOGLE_AI_KEY", "legacy-google-test-key")
        configured = lp.get_configured_providers()
        assert [p.name for p in configured] == ["Google AI Studio"]
        assert lp._get_api_key(configured[0]) == "legacy-google-test-key"

        monkeypatch.setenv("GOOGLE_API_KEY", "new-google-test-key")
        configured = lp.get_configured_providers()
        assert lp._get_api_key(configured[0]) == "new-google-test-key"


class TestBuildChatLLM:
    def test_passes_provider_settings_and_timeout(self, monkeypatch):
        import langchain_openai

        captured = {}

        class FakeChatOpenAI:
            def __init__(self, **kwargs):
                captured.update(kwargs)

        monkeypatch.setattr(langchain_openai, "ChatOpenAI", FakeChatOpenAI)
        monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
        monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "12.5")

        provider = lp.get_configured_providers()[0]
        llm = lp.build_chat_llm(provider, temperature=0.1)

        assert isinstance(llm, FakeChatOpenAI)
        assert captured == {
            "model": "openai/gpt-oss-120b",
            "api_key": "test-groq-key",
            "base_url": "https://api.groq.com/openai/v1",
            "temperature": 0.1,
            "default_headers": {},
            "max_retries": 0,
            "timeout": 12.5,
        }

    def test_openrouter_headers_are_forwarded(self, monkeypatch):
        import langchain_openai

        captured = {}

        class FakeChatOpenAI:
            def __init__(self, **kwargs):
                captured.update(kwargs)

        monkeypatch.setattr(langchain_openai, "ChatOpenAI", FakeChatOpenAI)
        monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
        monkeypatch.setenv("LLM_PROVIDER_ORDER", "openrouter")

        provider = lp.get_configured_providers()[0]
        lp.build_chat_llm(provider, temperature=0.0)
        assert captured["default_headers"]["X-Title"] == "SmartAMR"
        assert captured["base_url"] == "https://openrouter.ai/api/v1"
        assert captured["model"] == "openrouter/free"

    def test_missing_key_raises_clear_error(self):
        provider = lp.get_all_providers()[0]  # Groq, no key set
        with pytest.raises(RuntimeError, match="not configured"):
            lp.build_chat_llm(provider)


class TestInvokeWithFailover:
    def test_no_configured_providers_raises(self):
        with pytest.raises(RuntimeError, match="No LLM provider available"):
            lp.invoke_with_failover(lambda llm: "never", purpose="TEST")

    def test_non_rate_limit_error_fails_over_immediately(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
        monkeypatch.setenv("GOOGLE_API_KEY", "test-google-key")
        monkeypatch.setenv("LLM_MAX_RETRIES", "3")
        monkeypatch.setenv("LLM_RETRY_DELAY", "0.01")

        attempts = []
        sleeps = []
        monkeypatch.setattr(lp.time, "sleep", lambda seconds: sleeps.append(seconds))

        def fake_build(provider, temperature=0.3):
            return SimpleNamespace(name=provider.name, temperature=temperature)

        monkeypatch.setattr(lp, "build_chat_llm", fake_build)

        def call_fn(llm):
            attempts.append(llm.name)
            if llm.name == "Groq":
                raise ValueError("invalid request payload")
            return "google-result"

        result = lp.invoke_with_failover(call_fn, temperature=0.0, purpose="TEST")
        assert result == "google-result"
        assert attempts == ["Groq", "Google AI Studio"]
        assert sleeps == []  # non-rate-limit errors skip retries

    def test_rate_limit_retries_then_fails_over(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
        monkeypatch.setenv("GOOGLE_API_KEY", "test-google-key")
        monkeypatch.setenv("LLM_MAX_RETRIES", "2")
        monkeypatch.setenv("LLM_RETRY_DELAY", "0.25")

        attempts = []
        sleeps = []
        monkeypatch.setattr(lp.time, "sleep", lambda seconds: sleeps.append(seconds))
        monkeypatch.setattr(
            lp,
            "build_chat_llm",
            lambda provider, temperature=0.3: SimpleNamespace(
                name=provider.name, temperature=temperature
            ),
        )

        class RateLimitError(Exception):
            status_code = 429

        def call_fn(llm):
            attempts.append(llm.name)
            if llm.name == "Groq":
                raise RateLimitError("429 rate limit exceeded")
            return "recovered"

        result = lp.invoke_with_failover(call_fn, purpose="TEST")
        assert result == "recovered"
        assert attempts == ["Groq", "Groq", "Google AI Studio"]
        assert sleeps == [0.25]  # only between the two Groq attempts

    def test_rate_limit_retry_succeeds_on_same_provider(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
        monkeypatch.setenv("LLM_MAX_RETRIES", "3")
        monkeypatch.setenv("LLM_RETRY_DELAY", "0")
        monkeypatch.setattr(lp.time, "sleep", lambda seconds: None)
        monkeypatch.setattr(
            lp,
            "build_chat_llm",
            lambda provider, temperature=0.3: SimpleNamespace(name=provider.name),
        )

        attempts = []

        def call_fn(llm):
            attempts.append(llm.name)
            if len(attempts) < 2:
                raise RuntimeError("too many requests")
            return "ok"

        assert lp.invoke_with_failover(call_fn, purpose="TEST") == "ok"
        assert attempts == ["Groq", "Groq"]

    def test_all_providers_failing_raises_redacted_summary(self, monkeypatch):
        groq_secret = "gsk-test-secret-value-123"
        google_secret = "gg-test-secret-value-456"
        monkeypatch.setenv("GROQ_API_KEY", groq_secret)
        monkeypatch.setenv("GOOGLE_API_KEY", google_secret)
        monkeypatch.setenv("LLM_MAX_RETRIES", "1")

        monkeypatch.setattr(
            lp,
            "build_chat_llm",
            lambda provider, temperature=0.3: SimpleNamespace(name=provider.name),
        )

        def always_fail(_llm):
            raise RuntimeError(
                f"auth failed using {groq_secret} and {google_secret}"
            )

        with pytest.raises(RuntimeError) as excinfo:
            lp.invoke_with_failover(always_fail, purpose="RAG")

        message = str(excinfo.value)
        assert "RAG failed on all configured LLM providers" in message
        assert "Groq:" in message
        assert "Google AI Studio:" in message
        assert "***" in message
        assert groq_secret not in message
        assert google_secret not in message

    def test_google_legacy_key_works_end_to_end(self, monkeypatch):
        monkeypatch.setenv("GOOGLE_AI_KEY", "legacy-google-test-key")
        monkeypatch.setattr(
            lp,
            "build_chat_llm",
            lambda provider, temperature=0.3: SimpleNamespace(name=provider.name),
        )
        result = lp.invoke_with_failover(
            lambda llm: f"ok:{llm.name}", purpose="TEST"
        )
        assert result == "ok:Google AI Studio"


class TestErrorHelpers:
    def test_redact_removes_all_provider_keys(self, monkeypatch):
        secrets = {
            "GROQ_API_KEY": "groq-secret-1",
            "GOOGLE_API_KEY": "google-secret-2",
            "GOOGLE_AI_KEY": "google-legacy-secret-3",
            "OPENROUTER_API_KEY": "openrouter-secret-4",
            "HUGGINGFACEHUB_API_TOKEN": "hf-secret-5",
        }
        for key, value in secrets.items():
            monkeypatch.setenv(key, value)
        message = "failed with " + ", ".join(secrets.values()) + " [keep-this]"
        redacted = lp._redact(message)
        for value in secrets.values():
            assert value not in redacted
        assert redacted.count("***") == len(secrets)
        assert "keep-this" in redacted

    @pytest.mark.parametrize(
        "exc",
        [
            type("RateLimitStatus", (Exception,), {"status_code": 429})("limit"),
            type("ResponseStatus", (Exception,), {})(),
            RuntimeError("Rate limit exceeded"),
            RuntimeError("Too Many Requests"),
            RuntimeError("RESOURCE_EXHAUSTED"),
            RuntimeError("quota exceeded for project"),
            RuntimeError("HTTP 429 returned"),
        ],
    )
    def test_rate_limit_detection_true(self, exc):
        if type(exc).__name__ == "ResponseStatus":
            exc.response = SimpleNamespace(status_code=429)
        assert lp._is_rate_limit_error(exc) is True

    @pytest.mark.parametrize(
        "exc",
        [
            RuntimeError("invalid api key"),
            ValueError("model not found"),
            type("BadRequest", (Exception,), {"status_code": 400})("bad"),
        ],
    )
    def test_rate_limit_detection_false(self, exc):
        assert lp._is_rate_limit_error(exc) is False
