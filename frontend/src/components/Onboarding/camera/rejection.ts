// What the applicant reads when the server refuses an upload (a `CaptureRejected` code from
// ekyc.capture) or the session. Fixed templates; the code itself is never shown.

import { AxiosError } from "axios"

const MESSAGES: Record<string, string> = {
  IMAGE_FORMAT: "We couldn't use that photo. Let's take it again.",
  IMAGE_TOO_LARGE: "We couldn't use that photo. Let's take it again.",
  IMAGE_TOO_SMALL: "The photo is too small. Move closer and try again.",
  CLIP_TOO_LONG: "That took too long. Let's try again.",
  CLIP_TOO_SHORT: "The recording was too short. Let's try again.",
  CLIP_GAP: "The recording stuttered. Close other apps and try again.",
  CLIP_FRAME_RATE: "The recording stuttered. Close other apps and try again.",
  CLIP_RESOLUTION:
    "Your camera's picture is too small. Please use another device.",
  LIVENESS_SESSION_EXPIRED: "That took too long. Let's try again.",
  LIVENESS_SESSION_INVALID: "Let's try that again.",
  LIVENESS_SESSION_LIMIT: "Too many attempts. Please try again later.",
}
// Rejections a retry on the same device cannot fix: the camera's picture is too small or the
// browser records a codec the server refuses. Retrying would only spend the day's sessions.
const DEVICE: Record<string, string> = {
  CLIP_RESOLUTION: MESSAGES.CLIP_RESOLUTION,
  IMAGE_TOO_SMALL: MESSAGES.CLIP_RESOLUTION, // the still is the camera's own frame size
  CLIP_CODEC:
    "This browser's recording can't be used. Please try another browser.",
}
export const CAMERA_TOO_SMALL = MESSAGES.CLIP_RESOLUTION
export const CANNOT_RECORD =
  "This browser can't record video. Please try another browser."
const FALLBACK = "We couldn't use that. Let's try again."
const NETWORK = "Connection problem. Check your internet and try again."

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
