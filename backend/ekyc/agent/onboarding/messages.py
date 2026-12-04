"""Vietnamese applicant copy with closed, prewritten slot values."""

_DEFAULT_HINT = "frame"
_RETAKE_HINTS = {
    "frame": "Giữ thẻ nằm gọn trong khung.",
    "lighting": "Tránh ánh sáng phản chiếu trên thẻ.",
    "blur": "Giữ máy và thẻ yên để ảnh rõ nét.",
    "side": "Chụp đúng mặt thẻ được yêu cầu.",
}
_STATUS_MESSAGES = {
    "approved": "Đã xác minh.",
    "in_review": "Hồ sơ đang được xem xét.",
    "unsupported": "Loại giấy tờ này chưa được hỗ trợ. Vui lòng dùng đúng giấy tờ được yêu cầu.",
    "uncertain": "Chưa xác định được loại giấy tờ. Bạn có thể chụp lại hoặc yêu cầu nhân viên thẩm định.",
}


def applicant_message(status: str, *, retake_hint: str | None) -> str:
    if status == "retake":
        hint = _RETAKE_HINTS.get(retake_hint or "", _RETAKE_HINTS[_DEFAULT_HINT])
        return f"Vui lòng chụp lại hai mặt thẻ. {hint}"
    return _STATUS_MESSAGES.get(status, "Hồ sơ đang được xử lý.")
