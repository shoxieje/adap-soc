"""Checks B: person. #5 face match, #6 liveness, #7 deepfake (report-only), #9 duplicate face."""

from ekyc.checks.base import StubCheck

FACE_MATCH = StubCheck(name="face_match", number=5)
LIVENESS = StubCheck(name="liveness", number=6)
DEEPFAKE = StubCheck(name="deepfake", number=7)
DUPLICATE_FACE = StubCheck(name="duplicate_face", number=9)
