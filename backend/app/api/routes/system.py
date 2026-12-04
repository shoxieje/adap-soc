"""What this deployment runs (staff): environment, policy version, LLM, inference backend and
every pinned model from `models.yaml` (D-038). Read-only; the System and Model registry pages."""

from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import ReviewerUser
from app.core.config import settings
from ekyc.checks.triton import inference_backend, triton_name
from ekyc.policy.engine import POLICY_CODE_VERSION
from ekyc.policy.thresholds import load_thresholds, thresholds_fingerprint
from ekyc.registry import load_registry

router = APIRouter(prefix="/system", tags=["system"])


class PinnedFile(BaseModel):
    name: str
    sha256: str
    triton_name: str


class PinnedModelInfo(BaseModel):
    model_id: str
    run: str
    stage: Literal["active", "candidate"]
    files: list[PinnedFile]
    c1_threshold: float | None


class SystemInfo(BaseModel):
    environment: Literal["development", "production"]
    policy_version: str
    llm_provider: str
    llm_model: str | None
    inference_backend: Literal["local", "triton"]
    models: list[PinnedModelInfo]


def system_info() -> SystemInfo:
    llm_on = settings.LLM_PROVIDER != "disabled"
    return SystemInfo(
        environment="development"
        if settings.FASTAPI_ENV == "development"
        else "production",
        policy_version=f"{POLICY_CODE_VERSION}+{thresholds_fingerprint(load_thresholds())[:12]}",
        llm_provider=settings.LLM_PROVIDER,
        llm_model=settings.LLM_MODEL if llm_on else None,
        inference_backend=inference_backend(),
        models=[
            PinnedModelInfo(
                model_id=m.model_id,
                run=m.run,
                stage=m.stage,
                files=[
                    PinnedFile(
                        name=name,
                        sha256=sha,
                        triton_name=triton_name(m.model_id, name, sha),
                    )
                    for name, sha in m.files.items()
                ],
                c1_threshold=m.c1_threshold,
            )
            for m in load_registry().values()
        ],
    )


@router.get("", response_model=SystemInfo)
def read_system(_: ReviewerUser) -> Any:
    return system_info()
