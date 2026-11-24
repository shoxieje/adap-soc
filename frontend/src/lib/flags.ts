import type { Decision } from "@/client"

type Flag = NonNullable<Decision["flags"]>[number]

/** Why a case is AMBER or RED, in words for the reviewer (decision.py `Flag`). */
export const FLAG_LABEL: Record<Flag, string> = {
  BLACKLISTED: "Blacklisted",
  DUPLICATE_IDENTITY: "Duplicate identity",
  FORGED_DOCUMENT: "Forged document",
  ID_RULE_VIOLATION: "ID rule violation",
  FACE_MISMATCH: "Face mismatch",
  SPOOF_SUSPECTED: "Spoof suspected",
  DEEPFAKE_SUSPECTED: "Deepfake suspected",
  SUSPICIOUS_ATTEMPTS: "Suspicious attempts",
  RETRY_EXHAUSTED: "Retakes used up",
  OCR_UNCERTAIN: "OCR uncertain",
  CHECK_ERROR: "Check error",
  CHECK_MISSING: "Check missing",
}
