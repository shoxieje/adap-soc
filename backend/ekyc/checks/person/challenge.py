"""#6 active part: was the server's challenge performed, in order, with a plausible head path?

Each analysed frame gets a pose label from its landmarks, relative to the applicant's own
"straight" pose (the still, taken at the "look straight" step, D-035). Runs of one label held
for `MIN_HOLD` frames are the actions performed; transitions and unlabelled frames between
them are skipped. The performed actions must be exactly the challenge, in order.

Pure functions, no models: `liveness.py` feeds them poses.

The bounds below are first settings, from the landmark geometry (a ~15 degree turn moves the
nose about 0.15 of the eye-to-mouth distance). They are set on the team's consented
recordings (D-036) and the run goes in the experiment log; until then a genuine applicant who
barely turns can fail and is asked to retake (R2 budget).
"""

from dataclasses import dataclass

from ekyc.checks.person.faces import Pose

TURN = 0.15  # |yaw - straight yaw| for a turn
LOOK_UP = 0.10  # drop of pitch below the straight pitch for "look up"
CENTRE = 0.5  # within this share of both bounds = straight
MIN_HOLD = 2  # frames in a row for a label to count as performed
# Largest pose change per 100 ms between two consecutive frames: beyond it the head would have
# to move faster than a head can, so the clip was cut or spliced there. A gap longer than one
# grid slot (a dropped frame) is scaled to 100 ms, up to MAX_GAP_MS. Capture bounds gaps between
# decoded frames, not between frames with a face: across a longer face-absent gap the pose is
# compared unscaled, so the face must come back about where it left (a splice across blank
# frames is a jump; a genuine face that was lost for a moment is not).
MAX_STEP = 0.5
SLOT_MS = 100
MAX_GAP_MS = 500

ACTIONS = ("turn_left", "turn_right", "look_up")
STRAIGHT = "straight"


def label(p: Pose, straight: Pose) -> str | None:
    """The pose's label relative to the applicant's straight pose; None in between."""
    turn = (
        p.yaw - straight.yaw
    ) / TURN  # > 0: the applicant's own left (clip unmirrored)
    up = (straight.pitch - p.pitch) / LOOK_UP
    if abs(turn) < CENTRE and abs(up) < CENTRE:
        return STRAIGHT
    if abs(turn) >= 1 and abs(turn) >= up:
        return "turn_left" if turn > 0 else "turn_right"
    if up >= 1:
        return "look_up"
    return None


@dataclass(frozen=True)
class Performed:
    action: str
    peak: int  # index into the frames given, of the frame furthest from straight


def performed_actions(
    labels: list[str | None], poses: list[Pose], straight: Pose
) -> list[Performed]:
    """The actions held for MIN_HOLD frames, in order, repeats of one action merged."""
    runs: list[tuple[str, int, int]] = []  # label, first index, last index
    for i, lab in enumerate(labels):
        if lab is not None and runs and runs[-1][0] == lab and runs[-1][2] == i - 1:
            runs[-1] = (lab, runs[-1][1], i)
        elif lab is not None:
            runs.append((lab, i, i))
    out: list[Performed] = []
    for lab, a, b in runs:
        if lab == STRAIGHT or b - a + 1 < MIN_HOLD:
            continue
        peak = max(range(a, b + 1), key=lambda i: _distance(poses[i], straight))
        if out and out[-1].action == lab:  # the same action again after a pause
            if _distance(poses[peak], straight) > _distance(
                poses[out[-1].peak], straight
            ):
                out[-1] = Performed(lab, peak)
            continue
        out.append(Performed(lab, peak))
    return out


def _distance(p: Pose, straight: Pose) -> float:
    return max(
        abs(p.yaw - straight.yaw) / TURN, abs(p.pitch - straight.pitch) / LOOK_UP
    )


def max_step(poses: list[Pose], t_ms: list[int]) -> float:
    """The largest pose change per SLOT_MS between consecutive frames; a gap over MAX_GAP_MS
    is not scaled down (see MAX_STEP)."""
    steps = [
        max(abs(b.yaw - a.yaw), abs(b.pitch - a.pitch))
        * (SLOT_MS / max(tb - ta, SLOT_MS) if tb - ta <= MAX_GAP_MS else 1.0)
        for a, b, ta, tb in zip(poses, poses[1:], t_ms, t_ms[1:], strict=False)
    ]
    return max(steps, default=0.0)


def challenge_reasons(
    expected: list[str], performed: list[Performed], step: float
) -> list[str]:
    """Reason codes for a challenge that was not performed; empty when it was."""
    asked = [a for a in expected if a != STRAIGHT]
    done = [p.action for p in performed]
    reasons: list[str] = []
    if done != asked:
        if sorted(done) == sorted(asked):
            reasons.append("CHALLENGE_WRONG_ORDER")
        else:
            reasons.append("CHALLENGE_NOT_PERFORMED")
    if step > MAX_STEP:
        reasons.append("POSE_JUMP")
    return reasons
