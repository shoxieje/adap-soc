import { useState } from "react"
import type { CardAdmission } from "@/client"
import { Button } from "@/components/ui/button"
import { tx, useI18n } from "@/lib/i18n"

export function admissionMessage(
  admission: Pick<CardAdmission, "action" | "code">,
): string {
  if (admission.action === "unsupported")
    return tx(
      "This ID type isn't supported yet. Please use a supported National ID card.",
      "Loại giấy tờ này chưa được hỗ trợ. Hãy dùng đúng giấy tờ được yêu cầu.",
    )
  if (admission.action === "uncertain")
    return tx(
      "We couldn't identify this document. Take a clearer photo or send it for manual review.",
      "Chưa xác định được loại giấy tờ. Chụp rõ hơn hoặc gửi nhân viên thẩm định.",
    )
  if (admission.action === "unavailable")
    return tx(
      "We can't verify your ID right now. Try again in a moment or send it for manual review.",
      "Chưa thể kiểm tra giấy tờ lúc này. Thử lại sau hoặc gửi nhân viên thẩm định.",
    )
  if (admission.action === "review")
    return tx(
      "The photo still isn't clear enough after several tries. Please send it for manual review.",
      "Ảnh vẫn chưa đủ rõ sau nhiều lần thử. Hãy gửi nhân viên thẩm định.",
    )
  const messages: Record<string, string> = {
    CAPTURE_LOW_CONTRAST: tx(
      "Text is too faint or the photo is too bright. Adjust your lighting and try again.",
      "Chữ quá nhạt hoặc ảnh quá sáng. Điều chỉnh ánh sáng và chụp lại.",
    ),
    CAPTURE_NOISY: tx(
      "The photo looks grainy. Move to better light and retake your ID.",
      "Ảnh bị nhiễu. Tăng ánh sáng và chụp lại giấy tờ.",
    ),
    CARD_BLURRED: tx(
      "The photo is blurry. Hold your phone and ID steady, then try again.",
      "Ảnh bị mờ. Giữ máy và thẻ yên rồi chụp lại.",
    ),
    GLARE_DETECTED: tx(
      "There's glare on the card. Tilt slightly to avoid reflections.",
      "Ảnh bị lóa. Tránh ánh sáng phản chiếu trên thẻ.",
    ),
    CARD_CROPPED: tx(
      "Fit the entire ID card inside the frame, with all four corners visible.",
      "Chụp trọn giấy tờ, đủ cả bốn góc và ở khoảng cách rõ nét.",
    ),
    CARD_NOT_FOUND: tx(
      "We couldn't find an ID card in the photo. Place your card inside the frame.",
      "Chưa thấy giấy tờ trong ảnh. Đặt giấy tờ vào khung.",
    ),
    WRONG_DOCUMENT_SIDE: tx(
      "That's the wrong side of the card. Flip it over and try again.",
      "Đây chưa đúng mặt thẻ. Lật thẻ và chụp lại mặt được yêu cầu.",
    ),
  }
  return (
    messages[admission.code] ??
    tx(
      "The photo isn't clear enough to read. Please try again.",
      "Ảnh chưa đủ rõ để kiểm tra. Vui lòng chụp lại.",
    )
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
  const { t, tx: tr } = useI18n()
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
        <p role="alert">
          {tr(
            "Couldn't submit. Check your connection and try again.",
            "Chưa gửi được. Kiểm tra kết nối rồi thử lại.",
          )}
        </p>
      )}
      {admission.action !== "review" && (
        <Button
          variant="secondary"
          className="bg-white text-black hover:bg-white/90"
          onClick={onRetry}
          disabled={sending}
        >
          {admission.action === "unsupported"
            ? tr("Use a supported ID", "Dùng giấy tờ được hỗ trợ")
            : t("common.retry")}
        </Button>
      )}
      {["uncertain", "unavailable", "review"].includes(admission.action) && (
        <Button
          variant="secondary"
          className="bg-white text-black hover:bg-white/90"
          onClick={review}
          disabled={sending}
        >
          {sending
            ? tr("Submitting…", "Đang gửi…")
            : tr("Send for manual review", "Gửi nhân viên thẩm định")}
        </Button>
      )}
    </div>
  )
}
