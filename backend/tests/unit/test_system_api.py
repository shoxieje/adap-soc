"""`GET /system`: what the deployment runs, read from the registry and settings."""

from app.api.routes.system import system_info
from ekyc.registry import load_registry


def test_system_info_lists_every_pinned_model_and_a_versioned_policy() -> None:
    info = system_info()
    assert {m.model_id for m in info.models} == set(load_registry())
    aml = next(m for m in info.models if m.model_id == "aml-1")
    assert aml.stage == "active"
    assert aml.c1_threshold is not None
    assert all(len(f.sha256) == 64 for m in info.models for f in m.files)
    assert info.policy_version.startswith("v3+")
    document = next(m for m in info.models if m.model_id == "DOC-1")
    assert document.run == "r03" and document.stage == "active"
    assert info.inference_backend in ("local", "triton")
    # A disabled LLM names no model.
    assert (info.llm_model is None) == (info.llm_provider == "disabled")
