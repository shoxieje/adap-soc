"""Synthetic RGB patches for the D-045 colour-flash scorer."""

from collections.abc import Sequence

import numpy as np
import pytest
from numpy.typing import NDArray

from ekyc.checks.person.faces import Face
from ekyc.checks.person.flash import flash_lit, flash_response, score_flash
from ekyc.contracts.liveness import FLASH_RGB, FlashSegment

FACE = Face(
    box=(20, 20, 100, 130),
    landmarks=((40, 50), (80, 50), (60, 72), (44, 90), (76, 90)),
    score=0.9,
)
BACKGROUND = (0, 0, 13, 13)
COLOURS = ("blue", "red", "white", "green", "red")
SEGMENTS = [
    FlashSegment(colour=colour, start_ms=500 * i, end_ms=500 * (i + 1))
    for i, colour in enumerate(COLOURS)
]


def flash_frame(colour: str | None) -> NDArray[np.uint8]:
    skin = np.array([140, 112, 96])
    if colour is not None:
        skin += np.asarray(FLASH_RGB[colour]) // 4
    rgb = np.empty((160, 160, 3), dtype=np.uint8)
    rgb[:] = (96, 96, 96)
    rgb[20:130, 20:100] = skin
    return rgb


def delayed_samples(
    colours: Sequence[str | None],
) -> list[tuple[int, NDArray[np.float64]]]:
    samples = []
    for t_ms in range(50, 3100, 100):
        segment = (t_ms - 200) // 500
        colour = colours[segment] if 0 <= segment < len(colours) else None
        response = flash_response(flash_frame(colour), FACE, BACKGROUND)
        assert response is not None
        samples.append((t_ms, response))
    return samples


def test_liveness_flash_finds_the_delayed_skin_response() -> None:
    score, delay, frames = score_flash(delayed_samples(COLOURS), SEGMENTS)

    assert score is not None and score > 0.95
    assert delay == pytest.approx(200, abs=50)
    assert frames == 25


def test_liveness_flash_finds_a_response_before_the_reported_start() -> None:
    reported = [
        FlashSegment(colour=s.colour, start_ms=s.start_ms + 400, end_ms=s.end_ms + 400)
        for s in SEGMENTS
    ]
    score, delay, frames = score_flash(delayed_samples(COLOURS), reported)

    assert score is not None and score > 0.95
    assert delay == -200
    assert frames == 25


def test_liveness_flash_scores_a_flat_print_zero() -> None:
    score, _, _ = score_flash(delayed_samples((None,) * 5), SEGMENTS)

    assert score == 0


def test_liveness_flash_scores_the_wrong_colour_order_low() -> None:
    wrong_order = ("green", "white", "blue", "red", "green")
    score, _, _ = score_flash(delayed_samples(wrong_order), SEGMENTS)

    assert score is not None and score < 0.5


def test_liveness_flash_subtracts_a_common_white_balance_shift() -> None:
    samples = []
    for t_ms in range(50, 2500, 100):
        # The scene's colour changes in sync with the challenge, but both surfaces have
        # the same chromaticity and the face is twice as bright as the background.
        background = 40 + np.asarray(FLASH_RGB[COLOURS[t_ms // 500]]) // 8
        rgb = flash_frame(None)
        rgb[:] = background
        rgb[20:130, 20:100] = 2 * background
        response = flash_response(rgb, FACE, BACKGROUND)
        assert response is not None
        assert response == pytest.approx([0, 0, 0])
        samples.append((t_ms, response))

    assert score_flash(samples, SEGMENTS)[0] == 0


def test_liveness_flash_needs_eight_frames_in_the_aligned_segments() -> None:
    samples = delayed_samples(COLOURS)[:7]
    response = samples[-1][1]
    samples += [(t_ms, response) for t_ms in range(3100, 4000, 100)]

    assert score_flash(samples, SEGMENTS) == (None, None, 7)


def test_liveness_flash_needs_frames_in_every_segment_at_the_same_delay() -> None:
    samples = delayed_samples(COLOURS)[
        2:12
    ]  # ten frames of the delayed first two colours

    assert score_flash(samples, SEGMENTS) == (None, None, 10)


def test_liveness_flash_mask_includes_gaps_and_the_delay_boundary() -> None:
    segments = SEGMENTS[1::2]

    assert not flash_lit(299, segments)
    assert flash_lit(300, segments)
    assert flash_lit(1200, segments)
    assert flash_lit(2600, segments)
    assert not flash_lit(2601, segments)
    assert not flash_lit(500, [])
