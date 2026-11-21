from collections.abc import Mapping
from typing import Any
from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_current_reviewer, get_db
from app.api.main import api_router
from app.api.routes.cases import get_m1_llm
from app.models import CheckRun
from ekyc.agent.llm import T


def test_reviewer_gets_summary_from_latest_m1_checks() -> None:
    class ScriptedLLM:
        called = False

        def structured(
            self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
        ) -> T:
            self.called = True
            assert prompt_id == "m1_result_explanation/v1"
            assert data["result"] == "amber"
            assert len(data["facts"]) == 1
            return schema.model_validate({"reason": data["facts"][0]})

    row = CheckRun(
        case_id="case-synthetic",
        source="app",
        trace_id="trace-synthetic",
        input_refs={},
        input_hash="test",
        content_hash="test",
        cold_start=False,
        check_name="face_match",
        score=0.2,
        direction="higher_is_safer",
        threshold=0.3,
        status="grey",
        reasons=[],
        evidence={},
        model_version="test",
        latency_ms=0,
        timings_ms={},
    )
    session = MagicMock()
    session.exec.return_value = [row, row.model_copy(update={"score": 0.9})]
    llm = ScriptedLLM()
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_current_reviewer] = lambda: None
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_m1_llm] = lambda: llm

    with TestClient(app) as client:
        response = client.get(
            "/cases/case-synthetic/m1-summary", params={"result": "AMBER"}
        )
        assert response.status_code == 200, response.text
        assert response.json() == {
            "case_id": "case-synthetic",
            "result": "AMBER",
            "reason": (
                "Đối chiếu khuôn mặt: nằm trong vùng chưa chắc chắn, "
                "điểm 0.2, ngưỡng 0.3, điểm cao hơn an toàn hơn."
            ),
        }
        assert llm.called
        assert response.headers["Cache-Control"] == "no-store"

        session.exec.return_value = []
        assert (
            client.get(
                "/cases/missing/m1-summary", params={"result": "AMBER"}
            ).status_code
            == 404
        )
