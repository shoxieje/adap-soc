// What the applicant reads when the server refuses an upload (a `CaptureRejected` code from
// ekyc.capture) or the session. Fixed templates; the code itself is never shown.

import { AxiosError } from "axios"

const MESSAGES: Record<string, string> = {
  IMAGE_FORMAT: "Ảnh chưa dùng được. Chụp lại nhé.",
  IMAGE_TOO_LARGE: "Ảnh chưa dùng được. Chụp lại nhé.",
  IMAGE_TOO_SMALL: "Ảnh quá nhỏ. Đưa lại gần rồi thử lại.",
  CLIP_TOO_LONG: "Lâu quá rồi. Thử lại nhé.",
  CLIP_TOO_SHORT: "Video ngắn quá. Thử lại nhé.",
  CLIP_GAP: "Video bị giật. Tắt bớt ứng dụng khác rồi thử lại.",
  CLIP_FRAME_RATE: "Video bị giật. Tắt bớt ứng dụng khác rồi thử lại.",
  FLASH_TIMING:
    "Máy chạy chậm khi đổi màu màn hình. Tắt bớt ứng dụng khác rồi thử lại.",
  CLIP_RESOLUTION:
    "Camera của máy này cho ảnh quá nhỏ. Hãy dùng thiết bị khác.",
  LIVENESS_SESSION_EXPIRED: "Lâu quá rồi. Thử lại nhé.",
  LIVENESS_SESSION_INVALID: "Thử lại nhé.",
  LIVENESS_SESSION_LIMIT: "Bạn đã thử nhiều lần. Vui lòng quay lại sau.",
}
// Rejections a retry on the same device cannot fix: the camera's picture is too small or the
// browser records a codec the server refuses. Retrying would only spend the day's sessions.
const DEVICE: Record<string, string> = {
  CLIP_RESOLUTION: MESSAGES.CLIP_RESOLUTION,
  IMAGE_TOO_SMALL: MESSAGES.CLIP_RESOLUTION, // the still is the camera's own frame size
  CLIP_CODEC:
    "Trình duyệt này quay video không dùng được. Hãy thử trình duyệt khác.",
}
export const CAMERA_TOO_SMALL = MESSAGES.CLIP_RESOLUTION
export const CANNOT_RECORD =
  "Trình duyệt này không quay được video. Hãy thử trình duyệt khác."
const FALLBACK = "Chưa dùng được. Thử lại nhé."
const NETWORK = "Mất kết nối. Kiểm tra mạng rồi thử lại."

export function rejectionCode(err: unknown): string | null {
  if (!(err instanceof AxiosError)) return null
  const detail = (err.response?.data as { detail?: unknown } | undefined)
    ?.detail
  if (detail && typeof detail === "object" && "code" in detail)
    return String((detail as { code: unknown }).code)
  return null
}

export function rejectionMessage(err: unknown): string {
  if (err instanceof AxiosError && !err.response) return NETWORK
  const code = rejectionCode(err)
  return (code && MESSAGES[code]) || FALLBACK
}

/** The message when the rejection is final for this device, else null. */
export function deviceProblem(err: unknown): string | null {
  const code = rejectionCode(err)
  return (code && DEVICE[code]) || null
}
