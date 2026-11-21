"""Checks B: person. #5 face match, #6 liveness, #7 deepfake (report-only), #9 duplicate face."""

from ekyc.checks.person.deepfake import Deepfake
from ekyc.checks.person.duplicate import DuplicateFace
from ekyc.checks.person.face_match import FaceMatch
from ekyc.checks.person.liveness import Liveness

FACE_MATCH = FaceMatch()
LIVENESS = Liveness()
DEEPFAKE = Deepfake()
DUPLICATE_FACE = DuplicateFace()
