"""Deployment secrets are created privately and never replaced by a second setup."""

import os
import stat
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def test_upload_api_and_checks_worker_share_the_pinned_triton_service() -> None:
    deployment = yaml.safe_load((ROOT / "compose.deploy.yml").read_text())
    for name in ("backend", "worker-checks"):
        service = deployment["services"][name]
        assert service["environment"]["EKYC_INFERENCE_BACKEND"] == "triton"
        assert service["environment"]["TRITON_GRPC_URL"] == "triton:8001"
        assert service["depends_on"]["triton"] == {
            "condition": "service_healthy",
            "required": True,
        }


def test_deployment_follows_a_passed_check_on_main_from_the_laptop_runner() -> None:
    ci = yaml.safe_load((ROOT / ".github/workflows/check.yml").read_text())
    deployment = yaml.safe_load((ROOT / ".github/workflows/deploy.yml").read_text())
    assert all(job["runs-on"] == "self-hosted" for job in ci["jobs"].values())
    trigger = deployment[True]["workflow_run"]  # PyYAML reads the key `on` as True
    assert trigger == {
        "workflows": ["check"],
        "types": ["completed"],
        "branches": ["main"],
    }
    job = deployment["jobs"]["deploy"]
    assert "team-163" in job["runs-on"]
    assert "github.event.workflow_run.conclusion == 'success'" in job["if"]
    assert "github.event.workflow_run.event == 'push'" in job["if"]
    assert deployment["concurrency"]["cancel-in-progress"] is False


def test_deploy_env_creates_private_secrets_without_printing_them(
    tmp_path: Path,
) -> None:
    target = tmp_path / ".env"
    result = subprocess.run(
        [sys.executable, str(ROOT / "deploy/init_env.py"), str(target)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    values = dict(
        line.split("=", 1)
        for line in target.read_text().splitlines()
        if line and not line.startswith("#")
    )
    keys = (
        "SECRET_KEY",
        "POSTGRES_PASSWORD",
        "FIRST_SUPERUSER_PASSWORD",
        "IMAGE_STORE_KEY",
    )
    secrets = [values[key] for key in keys]
    assert len(set(secrets)) == 4
    assert all(len(secret) >= 43 for secret in secrets)
    assert all(secret not in result.stdout + result.stderr for secret in secrets)
    assert values["LLM_PROVIDER"] == "disabled"
    assert "FASTAPI_ENV" not in values
    if os.name == "posix":
        assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_deploy_env_never_overwrites_existing_credentials(tmp_path: Path) -> None:
    target = tmp_path / ".env"
    target.write_text("keep-existing-credentials\n")
    result = subprocess.run(
        [sys.executable, str(ROOT / "deploy/init_env.py"), str(target)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert target.read_text() == "keep-existing-credentials\n"
