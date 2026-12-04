"""Candidate checkpoints survive interruption and cannot overwrite earlier epochs."""

from pathlib import Path

import pytest
import torch
from safetensors.torch import load_file

from ekyc.checks.document.train_type import save_checkpoint


def test_document_checkpoint_round_trips_without_pickle_and_never_overwrites(
    tmp_path: Path,
) -> None:
    model = torch.nn.Linear(3, 2)
    checkpoint = tmp_path / "epoch-01.safetensors"
    digest = save_checkpoint(model, checkpoint)
    restored = load_file(checkpoint)
    assert len(digest) == 64
    assert all(
        torch.equal(value, restored[key]) for key, value in model.state_dict().items()
    )
    with pytest.raises(FileExistsError, match="frozen"):
        save_checkpoint(model, checkpoint)
