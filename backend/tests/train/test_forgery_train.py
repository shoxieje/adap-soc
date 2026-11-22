"""#4 training: a frozen block stays exactly as loaded, BatchNorm statistics included.

`make test-train`, not `make check`: torch and XGBoost bundle different OpenMP runtimes and
abort in one process.
"""

import pytest

pytest.importorskip("torch")  # the `train` dependency group
pytest.importorskip("torchvision")

import torch  # noqa: E402

from ekyc.checks.document.train import build, train_mode  # noqa: E402


def _frozen_state(net: torch.nn.Module, blocks: int) -> dict[str, torch.Tensor]:
    return {
        k: v.clone()
        for k, v in net.state_dict().items()
        if k.startswith("features.") and int(k.split(".")[1]) < blocks
    }


@pytest.mark.parametrize(("linear_probe", "blocks"), [(True, 9), (False, 3)])
def test_a_training_step_leaves_frozen_blocks_unchanged(
    linear_probe: bool, blocks: int
) -> None:
    net = build(linear_probe, freeze_blocks=3)
    before = _frozen_state(net, blocks)
    train_mode(net)
    params = [p for p in net.parameters() if p.requires_grad]
    opt = torch.optim.SGD(params, lr=0.1)
    x = torch.randn(4, 3, 64, 96) * 3 + 1  # far from ImageNet's statistics
    torch.nn.functional.cross_entropy(net(x), torch.tensor([0, 1, 2, 0])).backward()  # type: ignore[no-untyped-call]
    opt.step()
    after = _frozen_state(net, blocks)
    assert before.keys() == after.keys()
    assert all(torch.equal(before[k], after[k]) for k in before)


def test_train_mode_still_trains_the_head() -> None:
    net = build(True)
    train_mode(net)
    assert net.get_submodule("classifier").training
