import { useState } from "react"
import type { CardAdmission } from "@/client"
import { Button } from "@/components/ui/button"

export function admissionMessage(
  admission: Pick<CardAdmission, "action" | "code">,
): string {
  if (admission.action === "unsupported")
    return "Loại giấy tờ này chưa được hỗ trợ. Hãy dùng đúng giấy tờ được yêu cầu."
  if (admission.action === "uncertain")
    return "Chưa xác định được loại giấy tờ. Chụp rõ hơn hoặc gửi nhân viên thẩm định."
  if (admission.action === "unavailable")
    return "Chưa thể kiểm tra giấy tờ lúc này. Thử lại sau hoặc gửi nhân viên thẩm định."
  if (admission.action === "review")
    return "Ảnh vẫn chưa đủ rõ sau nhiều lần thử. Hãy gửi nhân viên thẩm định."
  const messages: Record<string, string> = {
    CAPTURE_LOW_CONTRAST:
      "Chữ quá nhạt hoặc ảnh quá sáng. Điều chỉnh ánh sáng và chụp lại.",
    CAPTURE_NOISY: "Ảnh bị nhiễu. Tăng ánh sáng và chụp lại giấy tờ.",
    CARD_BLURRED: "Ảnh bị mờ. Giữ máy và thẻ yên rồi chụp lại.",
    GLARE_DETECTED: "Ảnh bị lóa. Tránh ánh sáng phản chiếu trên thẻ.",
    CARD_CROPPED: "Chụp trọn giấy tờ, đủ cả bốn góc và ở khoảng cách rõ nét.",
    CARD_NOT_FOUND: "Chưa thấy giấy tờ trong ảnh. Đặt giấy tờ vào khung.",
    WRONG_DOCUMENT_SIDE:
      "Đây chưa đúng mặt thẻ. Lật thẻ và chụp lại mặt được yêu cầu.",
  }
  return (
    messages[admission.code] ?? "Ảnh chưa đủ rõ để kiểm tra. Vui lòng chụp lại."
  )
}

export function CardRecovery({
  admission,
  onRetry,
  onReview,
}: {
  admission: CardAdmission
  onRetry: () => void
  onReview: () => void
}) {
  const [sending, setSending] = useState(false)
  const [failed, setFailed] = useState(false)
  const review = async () => {
    if (sending) return
    setSending(true)
    setFailed(false)
    try {
      await onReview()
    } catch {
      setFailed(true)
      setSending(false)
    }
  }
  return (
    <div
      role="status"
      className="flex max-w-sm flex-col items-center gap-3 text-center text-sm text-white"
    >
      <p>{admissionMessage(admission)}</p>
      {failed && (
        <p role="alert">Chưa gửi được. Kiểm tra kết nối rồi thử lại.</p>
      )}
      {admission.action !== "review" && (
        <Button
          variant="secondary"
          className="bg-white text-black hover:bg-white/90"
          onClick={onRetry}
          disabled={sending}
        >
          {admission.action === "unsupported"
            ? "Dùng giấy tờ được hỗ trợ"
            : "Thử lại"}
        </Button>
      )}
      {["uncertain", "unavailable", "review"].includes(admission.action) && (
        <Button
          variant="secondary"
          className="bg-white text-black hover:bg-white/90"
          onClick={review}
          disabled={sending}
        >
          {sending ? "Đang gửi…" : "Gửi nhân viên thẩm định"}
        </Button>
      )}
    </div>
  )
}
