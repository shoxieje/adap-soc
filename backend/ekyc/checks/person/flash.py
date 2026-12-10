"""D-045 flash response in RGB clip frames, using only landmarks and NumPy.

The pass mark (`FLASH_MIN` in liveness.py) is a stated rule, not measured: no public set
records faces under a screen flash, and the project uses no recordings. There is no response
amplitude floor for the same reason.
"""

from collections.abc import Sequence
from math import ceil
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from ekyc.contracts.liveness import FLASH_RGB, FlashSegment

if TYPE_CHECKING:
    from ekyc.checks.person.faces import Face

MIN_FLASH_DELAY_MS = -200  # recorder start and the first frame's timestamp can differ
MAX_FLASH_DELAY_MS = 600
DELAY_STEP_MS = 50  # half a frame at the clip's 10 fps
MIN_FLASH_FRAMES = 8


def flash_lit(t_ms: int, flash: Sequence[FlashSegment]) -> bool:
    """Mask the whole flash window, including gaps and both alignment margins."""
    return (
        bool(flash)
        and flash[0].start_ms + MIN_FLASH_DELAY_MS
        <= t_ms
        <= flash[-1].end_ms + MAX_FLASH_DELAY_MS
    )


def flash_response(
    rgb: NDArray[np.uint8], face: Face, background_box: tuple[int, int, int, int]
) -> NDArray[np.float64] | None:
    """Skin chromaticity minus background chromaticity for one upright RGB frame.

    Sample square patches above the eyes and between each eye, the nose and a mouth corner.
    Scale them to the inter-eye distance and clip them to the visible face box. Use the
    same background patch throughout the clip. RGB-sum normalization removes uniform
    exposure scaling. Background subtraction reduces common colour shifts.
    """
    height, width = rgb.shape[:2]
    left_eye, right_eye, nose, left_mouth, right_mouth = np.asarray(face.landmarks)
    eyes = (left_eye + right_eye) / 2
    mouth = (left_mouth + right_mouth) / 2
    centres = (
        eyes - 0.35 * (mouth - eyes),
        (left_eye + nose + 2 * left_mouth) / 4,
        (right_eye + nose + 2 * right_mouth) / 4,
    )
    radius = max(1, round(0.12 * float(np.linalg.norm(right_eye - left_eye))))
    left, top, right, bottom = face.box
    skin_patches = []
    for x, y in centres:
        cx, cy = round(x), round(y)
        x0, x1 = (
            max(0, ceil(left), cx - radius),
            min(width, ceil(right), cx + radius + 1),
        )
        y0, y1 = (
            max(0, ceil(top), cy - radius),
            min(height, ceil(bottom), cy + radius + 1),
        )
        if x0 >= x1 or y0 >= y1:
            return None
        skin_patches.append(rgb[y0:y1, x0:x1].reshape(-1, 3))

    x0, y0, x1, y1 = background_box
    background = rgb[y0:y1, x0:x1].mean(axis=(0, 1))
    skin = np.concatenate(skin_patches).mean(axis=0)
    skin_sum, background_sum = skin.sum(), background.sum()
    if skin_sum <= 0 or background_sum <= 0:
        return None
    return skin / skin_sum - background / background_sum


def score_flash(
    samples: Sequence[tuple[int, NDArray[np.float64]]], flash: Sequence[FlashSegment]
) -> tuple[float | None, int | None, int]:
    """Return the best correlation, its delay, and the number of frames used at that delay.

    Search delays from -200 to +600 ms. At each delay, require at least MIN_FLASH_FRAMES
    aligned samples and at least one in each segment. Centre each channel over those frames
    and take a single normalized dot product over all channels. A flat measured signal scores
    zero. If no delay can be scored, report the largest overlap.
    """
    if not samples or not flash:
        return None, None, 0

    times, responses = zip(*samples, strict=True)
    times_ms = np.asarray(times)
    measured = np.asarray(responses)
    starts = np.asarray([s.start_ms for s in flash])
    ends = np.asarray([s.end_ms for s in flash])
    colours = np.asarray([FLASH_RGB[s.colour] for s in flash], dtype=np.float64)
    colours /= colours.sum(axis=1, keepdims=True)

    best_score, best_delay, best_frames = None, None, 0
    max_frames = 0
    for delay in range(MIN_FLASH_DELAY_MS, MAX_FLASH_DELAY_MS + 1, DELAY_STEP_MS):
        shifted = times_ms - delay
        segment = np.searchsorted(starts, shifted, side="right") - 1
        covered = (segment >= 0) & (shifted < ends[segment])
        frames = int(covered.sum())
        max_frames = max(max_frames, frames)
        covered_segments = segment[covered]
        if frames < MIN_FLASH_FRAMES or np.unique(covered_segments).size < len(flash):
            continue
        expected = colours[covered_segments]
        expected -= expected.mean(axis=0)
        expected_norm = np.linalg.norm(expected)
        if expected_norm <= 1e-8:
            continue  # the sampled segments have no colour variation
        observed = measured[covered]
        observed -= observed.mean(axis=0)
        observed_norm = np.linalg.norm(observed)
        score = (
            0.0
            if observed_norm <= 1e-8
            else float(
                np.clip(
                    np.sum(observed * expected) / (observed_norm * expected_norm), -1, 1
                )
            )
        )
        if best_score is None or score > best_score:
            best_score, best_delay, best_frames = score, delay, frames

    return best_score, best_delay, max_frames if best_delay is None else best_frames
