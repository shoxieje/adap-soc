class CaptureRejected(Exception):
    """An upload that never reaches a check. `code` is a stable machine code, e.g.
    `CLIP_TOO_LONG`; the wizard maps it to a fixed message and asks for a retake."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail
