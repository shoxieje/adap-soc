import pytest

import app.llm as llm_config
from app.core.config import Settings, settings
from ekyc.agent.gemini import GeminiLLM
from ekyc.agent.llm import DisabledLLM


@pytest.mark.parametrize(
    ("provider", "key", "expected"),
    [
        ("disabled", "test-key", DisabledLLM),
        ("gemini", "", DisabledLLM),
        ("gemini", "test-key", GeminiLLM),
    ],
)
def test_provider_is_selected_from_settings(
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    key: str,
    expected: type[DisabledLLM] | type[GeminiLLM],
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", provider)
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
        assert isinstance(client, expected)
