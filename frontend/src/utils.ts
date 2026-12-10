import { AxiosError } from "axios"

const ERROR_CODE_MESSAGES: Record<string, string> = {
  LEGAL_HOLD:
    "This account cannot be deleted because verified eKYC records are under a 5-year AML legal retention hold.",
  SESSION_IN_PROGRESS:
    "Your verification is currently being processed. Please wait until it finishes before deleting your account.",
}

export function extractErrorMessage(err: Error): string {
  if (err instanceof AxiosError) {
    const errDetail = (err.response?.data as any)?.detail
    if (Array.isArray(errDetail) && errDetail.length > 0) {
      return errDetail[0].msg
    }
    if (typeof errDetail === "string") {
      return errDetail
    }
    if (
      errDetail &&
      typeof errDetail === "object" &&
      typeof errDetail.code === "string"
    ) {
      return ERROR_CODE_MESSAGES[errDetail.code] ?? errDetail.code
    }
    return err.message
  }
  return err.message || "Something went wrong."
}

export const handleError = function (this: (msg: string) => void, err: Error) {
  const errorMessage = extractErrorMessage(err)
  this(errorMessage)
}

export const getInitials = (name: string): string => {
  return name
    .split(" ")
    .slice(0, 2)
    .map((word) => word[0])
    .join("")
    .toUpperCase()
}
