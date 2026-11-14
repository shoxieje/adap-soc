"""LivenessCapture: the Lead -> M1 handoff for #6 (D-035).

The Lead's slice issues the challenge with a nonce, receives the recorded clip and the still,
decodes the clip at a fixed rate and writes one of these to the image store; M1's checks pick
the frames they analyse. A check receives it through `CheckInput.refs["liveness_capture"]`
(the `capture_id`) and loads it with `ekyc.storage.captures.load_liveness()`.

Conventions:
- `challenge` directions are the applicant's own left and right. The clip is never mirrored
  (only the browser preview is), so a turn to the applicant's left moves the nose towards the
  right of the image.
- `t_ms` is the decoded frame's real timestamp since the first frame. Frames are picked from
  a grid at `decode_fps`, never duplicated, so the spacing may be uneven where the recording
  dropped frames; trajectory speeds computed from `t_ms` are true.
- `still` is the full "look straight" image the browser grabbed at the end of the challenge,
  from inside the recording. #5 and #9 use it; #6 should check it shows the same person as
  the frames.
"""

from itertools import pairwise

from pydantic import BaseModel, ConfigDict, Field, model_validator

# The most frames a capture can hold: grid slots 0 to the cap (15 s) at the decode rate
# (10 fps), both ends included.
MAX_FRAMES = 151


class LivenessFrame(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    t_ms: int = Field(ge=0)  # since the first decoded frame
    image: str  # image-store reference, never raw bytes


class LivenessCapture(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    capture_id: str
    session_nonce: str
    # The actions the server asked for, in order, ending with "straight". The pool is M1's
    # call (A-010; `liveness_clip.challenge_pool` in thresholds.yaml).
    challenge: list[str] = Field(min_length=1)
    still: str  # image-store reference
    frames: list[LivenessFrame] = Field(min_length=1, max_length=MAX_FRAMES)
    decode_fps: int = Field(gt=0)
    duration_ms: int = Field(gt=0)  # of the recorded clip
    width: int = Field(gt=0)  # of every frame, upright
    height: int = Field(gt=0)

    @model_validator(mode="after")
    def _frames_in_time_order(self) -> LivenessCapture:
        times = [f.t_ms for f in self.frames]
        if any(a >= b for a, b in pairwise(times)):
            raise ValueError("frames must be strictly increasing in t_ms")
        return self
