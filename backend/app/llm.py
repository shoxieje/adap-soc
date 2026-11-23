"""Set up the configured LLM for the lifetime of an onboarding or batch run."""

from collections.abc import Iterator
from contextlib import contextmanager

import httpx

from app.core.config import settings
from ekyc.agent.gemini import GeminiLLM
from ekyc.agent.llm import DisabledLLM, LLMClient


@contextmanager
def configured_llm() -> Iterator[LLMClient]:
    key = settings.GEMINI_API_KEY
    if settings.LLM_PROVIDER == "disabled" or key is None:
        yield DisabledLLM()
        return

    with httpx.Client() as http:
        yield GeminiLLM(
            model=settings.LLM_MODEL, api_key=key.get_secret_value(), http=http
        )
