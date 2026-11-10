"""Load and fingerprint thresholds.yaml."""

import hashlib
from pathlib import Path

import yaml

from ekyc.contracts.thresholds import Thresholds

THRESHOLDS_PATH = Path(__file__).with_name("thresholds.yaml")


def load_thresholds(path: Path = THRESHOLDS_PATH) -> Thresholds:
    return Thresholds.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def thresholds_fingerprint(thresholds: Thresholds) -> str:
    """SHA-256 of the validated values (comments and key order do not count).

    Part of Decision.policy_version and of every run manifest (architecture §8).
    """
    return hashlib.sha256(thresholds.model_dump_json().encode()).hexdigest()
