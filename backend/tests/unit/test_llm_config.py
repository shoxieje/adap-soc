import pytest

import app.llm as llm_config
from app.core.config import Settings, settings
from ekyc.agent.gemini import GeminiLLM
from ekyc.agent.llm import DisabledLLM


@pytest.mark.parametrize(
    ("provider", "model", "key", "expected"),
    [
        ("disabled", "gemini-3.1-flash-lite", "test-key", DisabledLLM),
        ("gemini", "gemini-3.1-flash-lite", "", DisabledLLM),
        ("gemini", "gemini-unpriced", "test-key", DisabledLLM),
        ("gemini", "gemini-3.1-flash-lite", "test-key", GeminiLLM),
    ],
)
def test_provider_is_selected_from_settings(
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    model: str,
    key: str,
    expected: type[DisabledLLM] | type[GeminiLLM],
) -> None:
    """A provider is used only under the budget, and only for a model with a price."""
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv("LLM_MODEL", model)
    monkeypatch.setenv("GEMINI_API_KEY", key)

    class TestSettings(Settings):
        model_config = {**Settings.model_config, "env_file": None}

    test_settings = TestSettings.model_validate(
        settings.model_dump(
            exclude={
                "LLM_PROVIDER",
                "LLM_MODEL",
                "GEMINI_API_KEY",
            }
        )
    )
    monkeypatch.setattr(llm_config, "settings", test_settings)

    with llm_config.configured_llm() as client:
        if isinstance(client, llm_config.BudgetedLLM):
            client = client.inner
        assert isinstance(client, expected)
