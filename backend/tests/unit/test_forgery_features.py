"""#4's model input, shared by training and serving."""

import numpy as np
import pytest
from PIL import Image

from ekyc.checks.document.forgery_features import (
    INPUT_SIZE,
    attack_score,
    model_input,
    straighten,
)


def test_a_flat_card_is_resized_to_the_input_size() -> None:
    assert straighten(Image.new("RGB", (1000, 630))).size == INPUT_SIZE


def test_straighten_maps_the_quad_corners_to_the_output_corners() -> None:
    # a white card on black, its corners given TL TR BR BL; straightened, it fills the output
    img = Image.new("RGB", (400, 300), "black")
    img.paste(Image.new("RGB", (200, 126), "white"), (100, 80))
    quad = ((100, 80), (300, 80), (300, 206), (100, 206))
    card = np.asarray(straighten(img, quad))
    assert card.shape == (INPUT_SIZE[1], INPUT_SIZE[0], 3)
    assert card[5:-5, 5:-5].min() > 200  # no black background inside the card


def test_model_input_is_normalised_chw_float32() -> None:
    x = model_input(
        Image.new("RGB", INPUT_SIZE, (124, 116, 104))
    )  # about the ImageNet mean
    assert x.shape == (3, INPUT_SIZE[1], INPUT_SIZE[0])
    assert x.dtype == np.float32
    assert np.abs(x).max() < 0.05


def test_model_input_refuses_an_unstraightened_card() -> None:
    with pytest.raises(ValueError):
        model_input(Image.new("RGB", (100, 60)))


@pytest.mark.parametrize(
    ("probs", "score"),
    [([1.0, 0.0, 0.0], 0.0), ([0.2, 0.5, 0.3], 0.8), ([0.0, 0.0, 1.0], 1.0)],
)
def test_the_score_is_one_minus_p_genuine(probs: list[float], score: float) -> None:
    assert attack_score(np.array(probs)) == pytest.approx(score)
