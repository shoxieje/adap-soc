"""LivenessCapture: the Lead -> M1 handoff for #6 (D-035). DRAFT until C0.

The Lead's slice records the challenge as a clip, decodes it at a fixed rate and writes one of
these; M1's checks pick the frames they analyse. A check receives it through
`CheckInput.refs["liveness_capture"]` (the `capture_id`).
"""

from itertools import pairwise

from pydantic import BaseModel, ConfigDict, Field, model_validator


class LivenessFrame(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    t_ms: int = Field(ge=0)  # time since the recording started
    image: str  # reference, never raw bytes


class LivenessCapture(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    capture_id: str
    session_nonce: str
    # The steps the server asked for, in order. The pool is M1's call at C0 (A-010).
    challenge: list[str] = Field(min_length=1)
    still: str  # reference to the full-resolution "look straight" image, used by #5
    frames: list[LivenessFrame] = Field(min_length=1)

    @model_validator(mode="after")
    def _frames_in_time_order(self) -> LivenessCapture:
        times = [f.t_ms for f in self.frames]
        if any(a >= b for a, b in pairwise(times)):
            raise ValueError("frames must be strictly increasing in t_ms")
        return self
