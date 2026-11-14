"""Captures in the image store: how a check gets from a `capture_id` to its images.

A capture is a JSON record (`CardCapture` or `LivenessCapture`) stored under the reference
`cap-<capture_id>`, next to the image blobs it references. A check does:

    store = open_store()
    card = load_card(store, input.refs["card_front"])
    jpeg = store.get(card.image)
"""

from ekyc.contracts.capture import CardCapture
from ekyc.contracts.liveness import LivenessCapture
from ekyc.storage.store import ImageStore, new_ref


def new_capture_id() -> str:
    return new_ref("cap").removeprefix("cap-")


def save_capture(store: ImageStore, capture: CardCapture | LivenessCapture) -> None:
    store.put(f"cap-{capture.capture_id}", capture.model_dump_json().encode())


def load_card(store: ImageStore, capture_id: str) -> CardCapture:
    return CardCapture.model_validate_json(store.get(f"cap-{capture_id}"))


def load_liveness(store: ImageStore, capture_id: str) -> LivenessCapture:
    return LivenessCapture.model_validate_json(store.get(f"cap-{capture_id}"))
