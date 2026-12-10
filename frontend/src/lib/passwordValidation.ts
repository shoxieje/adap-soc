import { z } from "zod"

export const MIN_PASSWORD_LENGTH = 8
export const MAX_PASSWORD_LENGTH = 128
export const MAX_FULL_NAME_LENGTH = 255

// Keep in sync with backend/app/core/password_validation.py
const COMMON_WEAK_PASSWORDS = new Set([
  "12345678",
  "123456789",
  "1234567890",
  "00000000",
  "11111111",
  "password",
  "password1",
  "password123",
  "qwerty123",
  "admin123",
  "abc12345",
  "iloveyou",
  "changeme1",
  "welcome1",
])

export type PasswordErrorCode =
  | "required"
  | "edge_whitespace"
  | "control_char"
  | "too_short"
  | "too_long"
  | "too_common"
  | "weak_complexity"

const DEFAULT_MESSAGES: Record<PasswordErrorCode, string> = {
  required: "Mật khẩu không được để trống hoặc chỉ chứa dấu cách",
  edge_whitespace: "Mật khẩu không được có dấu cách ở đầu hoặc cuối",
  control_char: "Mật khẩu chứa ký tự không hợp lệ",
  too_short: `Mật khẩu cần ít nhất ${MIN_PASSWORD_LENGTH} ký tự`,
  too_long: `Mật khẩu tối đa ${MAX_PASSWORD_LENGTH} ký tự`,
  too_common: "Mật khẩu quá phổ biến hoặc dễ đoán",
  weak_complexity:
    "Mật khẩu phải gồm ít nhất 1 chữ hoa, 1 chữ thường và 1 chữ số",
}

export function checkNewPassword(raw: string): PasswordErrorCode | null {
  if (!raw || raw.trim().length === 0) return "required"
  if (raw !== raw.trim()) return "edge_whitespace"
  for (let i = 0; i < raw.length; i++) {
    const code = raw.charCodeAt(i)
    if (code < 32 || code === 127) return "control_char"
  }
  if (raw.length < MIN_PASSWORD_LENGTH) return "too_short"
  if (raw.length > MAX_PASSWORD_LENGTH) return "too_long"
  if (new Set(raw).size === 1 || COMMON_WEAK_PASSWORDS.has(raw.toLowerCase())) {
    return "too_common"
  }
  const hasUpper = /[A-Z]/.test(raw)
  const hasLower = /[a-z]/.test(raw)
  const hasDigit = /\d/.test(raw)
  if (!(hasUpper && hasLower && hasDigit)) return "weak_complexity"
  return null
}

/** Strong password schema for sign-up, password reset, change password, and user creation. */
export function newPasswordSchema(
  messages: Partial<Record<PasswordErrorCode, string>> = {},
) {
  const text = { ...DEFAULT_MESSAGES, ...messages }
  return z.string().superRefine((value, ctx) => {
    const err = checkNewPassword(value)
    if (err) {
      ctx.addIssue({ code: "custom", message: text[err] })
    }
  })
}

/** Optional strong password schema for EditUser: empty string means keep existing password. */
export function optionalNewPasswordSchema(
  messages: Partial<Record<PasswordErrorCode, string>> = {},
) {
  const text = { ...DEFAULT_MESSAGES, ...messages }
  return z
    .string()
    .optional()
    .superRefine((value, ctx) => {
      if (!value) return
      const err = checkNewPassword(value)
      if (err) {
        ctx.addIssue({ code: "custom", message: text[err] })
      }
    })
}

/** Schema for existing passwords (login, current_password): enforces presence and max length only. */
export function existingPasswordSchema() {
  return z
    .string()
    .min(1, { message: "Nhập mật khẩu" })
    .max(MAX_PASSWORD_LENGTH, {
      message: `Mật khẩu tối đa ${MAX_PASSWORD_LENGTH} ký tự`,
    })
}

/** Trimmed full name schema matching Backend max_length=255. */
export function fullNameSchema(options: { required?: boolean } = {}) {
  if (options.required) {
    return z
      .string()
      .trim()
      .min(1, { message: "Nhập họ và tên" })
      .max(MAX_FULL_NAME_LENGTH, {
        message: `Họ và tên tối đa ${MAX_FULL_NAME_LENGTH} ký tự`,
      })
  }
  return z
    .string()
    .trim()
    .max(MAX_FULL_NAME_LENGTH, {
      message: `Họ và tên tối đa ${MAX_FULL_NAME_LENGTH} ký tự`,
    })
    .optional()
}
