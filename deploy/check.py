"""Private deployment smoke test, executed inside worker-checks by make deploy-check."""

import json
import os
import urllib.parse
import urllib.request

from sqlalchemy import text
from tritonclient.grpc import InferenceServerClient

from app.core.config import settings
from app.core.db import engine
from ekyc.checks.triton import inference_backend, triton_name
from ekyc.io import file_sha256
from ekyc.policy.engine import POLICY_CODE_VERSION
from ekyc.policy.thresholds import load_thresholds, thresholds_fingerprint
from ekyc.registry import MODELS_REGISTRY, load_registry
from ekyc.weights import weights_dir

assert settings.FASTAPI_ENV is None, "Deployment must not use development settings"
assert inference_backend() == "triton", "Checks must use Triton"
for path in ("/", "/api/v1/utils/health-check/"):
    with urllib.request.urlopen(f"http://backend:8000{path}", timeout=10) as response:
        assert response.status == 200
print("PASS built frontend and API health")

login = urllib.parse.urlencode(
    {
        "username": settings.FIRST_SUPERUSER,
        "password": settings.FIRST_SUPERUSER_PASSWORD,
    }
).encode()
with urllib.request.urlopen(
    urllib.request.Request("http://backend:8000/api/v1/login/access-token", data=login),
    timeout=10,
) as response:
    token = json.load(response)["access_token"]
with urllib.request.urlopen(
    urllib.request.Request(
        "http://backend:8000/api/v1/system",
        headers={"Authorization": f"Bearer {token}"},
    ),
    timeout=10,
) as response:
    runtime = json.load(response)
assert runtime["inference_backend"] == "triton", "Upload API must also use Triton"
assert runtime["environment"] == "production"
assert runtime["policy_version"] == (
    f"{POLICY_CODE_VERSION}+{thresholds_fingerprint(load_thresholds())[:12]}"
), "API and worker policy/thresholds differ"
expected_pins = {
    entry.model_id: (entry.run, entry.stage, entry.files)
    for entry in load_registry(MODELS_REGISTRY).values()
}
actual_pins = {
    entry["model_id"]: (
        entry["run"],
        entry["stage"],
        {file["name"]: file["sha256"] for file in entry["files"]},
    )
    for entry in runtime["models"]
}
assert actual_pins == expected_pins, "API and worker model pins differ"
print("PASS API and worker use identical Triton pins and policy/thresholds")

with engine.connect() as connection:
    version = connection.execute(
        text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
    ).scalar_one()
    # Both the app migrations and Procrastinate's startup migrations must have run.
    for table in ("user", "onboarding_session", "checkrun", "procrastinate_jobs"):
        assert connection.execute(
            text("SELECT to_regclass(:table)"), {"table": f'public."{table}"'}
        ).scalar_one(), f"Missing table: {table}"
    for table, column in (
        ("capture", "admission"),
        ("onboarding_session", "review_requested"),
    ):
        assert (
            connection.execute(
                text(
                    "SELECT count(*) FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = :table AND column_name = :column"
                ),
                {"table": table, "column": column},
            ).scalar_one()
            == 1
        ), f"Missing {table}.{column}"
print(f"PASS PostgreSQL, pgvector {version}, application and job tables")

count = 0
with InferenceServerClient("triton:8001") as client:
    assert client.is_server_ready(client_timeout=10), "Triton is not ready"
    loaded = client.get_model_repository_index(as_json=True, client_timeout=10)[
        "models"
    ]
    expected = set()
    for entry in load_registry(MODELS_REGISTRY).values():
        if entry.stage != "active":
            continue
        for filename, sha256 in entry.files.items():
            path = weights_dir() / entry.model_id / entry.run / filename
            assert path.is_file(), f"Missing pinned file: {entry.model_id}/{filename}"
            assert file_sha256(path) == sha256, (
                f"Wrong pinned file: {entry.model_id}/{filename}"
            )
            if filename.endswith(".onnx"):
                name = triton_name(entry.model_id, filename, sha256)
                expected.add(name)
                assert client.is_model_ready(name, client_timeout=10), (
                    f"Model not ready: {name}"
                )
                cfg = client.get_model_config(name, as_json=True, client_timeout=10)[
                    "config"
                ]
                assert cfg["instance_group"][0]["kind"] == "KIND_CPU"
                assert cfg["instance_group"][0]["count"] == 1
                assert cfg["parameters"]["intra_op_thread_count"]["string_value"] == "1"
                count += 1
    assert {model["name"] for model in loaded} == expected, (
        "Unexpected Triton model set"
    )
print(
    f"PASS all pinned weights, {count} CPU Triton models, one instance/thread per model"
)
print(
    json.dumps(
        {
            "status": "pass",
            "triton_models": count,
            "llm_provider": os.environ.get("LLM_PROVIDER", "disabled"),
        }
    )
)
