"""Reviewer summaries based on the M1 checks stored for a case."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlmodel import col, select

from app.api.deps import SessionDep, get_current_reviewer
from app.core.config import settings
from app.models import CheckRun
from ekyc.agent.agent import GeminiAgent
from ekyc.agent.llm import LLMClient
from ekyc.agent.tools import M1_CHECK_NAMES, M1ResultOutput
from ekyc.service import summarize_m1_result

router = APIRouter(prefix="/cases", tags=["cases"])


def get_m1_llm() -> LLMClient:
    key = settings.GEMINI_API_KEY
    return GeminiAgent(api_key=key.get_secret_value() if key else None)


@router.get("/{case_id}/m1-summary", dependencies=[Depends(get_current_reviewer)])
def get_m1_summary(
    case_id: str,
    result: Annotated[str, Query(min_length=1, max_length=64)],
    session: SessionDep,
    llm: Annotated[LLMClient, Depends(get_m1_llm)],
    response: Response,
) -> M1ResultOutput:
    """Summarize the latest app trace using the result supplied by the reviewer."""
    scope = (CheckRun.case_id == case_id, CheckRun.source == "app")
    latest_trace = (
        select(CheckRun.trace_id)
        .where(*scope)
        .order_by(col(CheckRun.created_at).desc(), col(CheckRun.id).desc())
        .limit(1)
        .scalar_subquery()
    )
    rows = session.exec(
        select(CheckRun)
        .where(
            *scope,
            CheckRun.trace_id == latest_trace,
            col(CheckRun.check_name).in_(sorted(M1_CHECK_NAMES)),
        )
        .order_by(col(CheckRun.created_at).desc(), col(CheckRun.id).desc())
    )
    latest: dict[str, CheckRun] = {}
    for row in rows:
        latest.setdefault(row.check_name, row)
    if not latest:
        raise HTTPException(status_code=404, detail="No M1 check results for this case")

    response.headers["Cache-Control"] = "no-store"
    return summarize_m1_result(
        case_id,
        result,
        [row.to_check_result() for row in latest.values()],
        llm=llm,
    )
