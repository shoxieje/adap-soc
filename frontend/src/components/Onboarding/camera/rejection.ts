// What the applicant reads when the server refuses an upload (a `CaptureRejected` code from
// ekyc.capture) or the session. Fixed templates; the code itself is never shown.

import { AxiosError } from "axios"

import { localizedRecord, tx } from "@/lib/i18n"

const MESSAGES: Record<string, string> = localizedRecord({
  IMAGE_FORMAT: [
    "We couldn't use that photo. Please try again.",
    "Ảnh chưa dùng được. Chụp lại nhé.",
  ],
  IMAGE_TOO_LARGE: [
    "We couldn't use that photo. Please try again.",
    "Ảnh chưa dùng được. Chụp lại nhé.",
  ],
  IMAGE_TOO_SMALL: [
    "Photo is too small. Move closer and try again.",
    "Ảnh quá nhỏ. Đưa lại gần rồi thử lại.",
  ],
  CLIP_TOO_LONG: [
    "That took a bit too long. Please try again.",
    "Lâu quá rồi. Thử lại nhé.",
  ],
  CLIP_TOO_SHORT: [
    "Video was too short. Please try again.",
    "Video ngắn quá. Thử lại nhé.",
  ],
  CLIP_GAP: [
    "Video was choppy. Close other apps and try again.",
    "Video bị giật. Tắt bớt ứng dụng khác rồi thử lại.",
  ],
  CLIP_FRAME_RATE: [
    "Video was choppy. Close other apps and try again.",
    "Video bị giật. Tắt bớt ứng dụng khác rồi thử lại.",
  ],
  FLASH_TIMING: [
    "Your device slowed down during the screen check. Close other apps and try again.",
    "Máy chạy chậm khi đổi màu màn hình. Tắt bớt ứng dụng khác rồi thử lại.",
  ],
  CLIP_RESOLUTION: [
    "This camera's resolution is too low. Please try another device.",
    "Camera của máy này cho ảnh quá nhỏ. Hãy dùng thiết bị khác.",
  ],
  LIVENESS_SESSION_EXPIRED: [
    "That took a bit too long. Please try again.",
    "Lâu quá rồi. Thử lại nhé.",
  ],
  LIVENESS_SESSION_INVALID: ["Please try again.", "Thử lại nhé."],
  LIVENESS_SESSION_LIMIT: [
    "You've tried several times. Please come back later.",
    "Bạn đã thử nhiều lần. Vui lòng quay lại sau.",
  ],
})
// Rejections a retry on the same device cannot fix: the camera's picture is too small or the
// browser records a codec the server refuses. Retrying would only spend the day's sessions.
const DEVICE: Record<string, string> = localizedRecord({
  CLIP_RESOLUTION: [
    "This camera's resolution is too low. Please try another device.",
    "Camera của máy này cho ảnh quá nhỏ. Hãy dùng thiết bị khác.",
  ],
  IMAGE_TOO_SMALL: [
    "This camera's resolution is too low. Please try another device.",
    "Camera của máy này cho ảnh quá nhỏ. Hãy dùng thiết bị khác.",
  ], // the still is the camera's own frame size
  CLIP_CODEC: [
    "This browser's video format isn't supported. Please try another browser.",
    "Trình duyệt này quay video không dùng được. Hãy thử trình duyệt khác.",
  ],
})

export function cameraTooSmallMessage(): string {
  return MESSAGES.CLIP_RESOLUTION
}

export function cannotRecordMessage(): string {
  return tx(
    "This browser can't record video. Please try another browser.",
    "Trình duyệt này không quay được video. Hãy thử trình duyệt khác.",
  )
}

export function rejectionCode(err: unknown): string | null {
  if (!(err instanceof AxiosError)) return null
  const detail = (err.response?.data as { detail?: unknown } | undefined)
    ?.detail
  if (detail && typeof detail === "object" && "code" in detail)
    return String((detail as { code: unknown }).code)
  return null
}

export function rejectionMessage(err: unknown): string {
  if (err instanceof AxiosError && !err.response) {
    return tx(
      "Connection lost. Check your internet and try again.",
      "Mất kết nối. Kiểm tra mạng rồi thử lại.",
    )
  }
  const code = rejectionCode(err)
  return (
    (code && MESSAGES[code]) ||
    tx(
      "We couldn't process that. Please try again.",
      "Chưa dùng được. Thử lại nhé.",
    )
  )
}

/** The message when the rejection is final for this device, else null. */
export function deviceProblem(err: unknown): string | null {
  const code = rejectionCode(err)
  return (code && DEVICE[code]) || null
}
