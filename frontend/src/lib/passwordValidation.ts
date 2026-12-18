import { z } from "zod"

import { t } from "./i18n"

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

function defaultMessages(): Record<PasswordErrorCode, string> {
  return {
    required: t("validation.password.required"),
    edge_whitespace: t("validation.password.edge_whitespace"),
    control_char: t("validation.password.control_char"),
    too_short: t("validation.password.too_short", { min: MIN_PASSWORD_LENGTH }),
    too_long: t("validation.password.too_long", { max: MAX_PASSWORD_LENGTH }),
    too_common: t("validation.password.too_common"),
    weak_complexity: t("validation.password.weak_complexity"),
  }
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
  return z.string().superRefine((value, ctx) => {
    const err = checkNewPassword(value)
    if (err) {
      const text = { ...defaultMessages(), ...messages }
      ctx.addIssue({ code: "custom", message: text[err] })
    }
  })
}

/** Optional strong password schema for EditUser: empty string means keep existing password. */
export function optionalNewPasswordSchema(
  messages: Partial<Record<PasswordErrorCode, string>> = {},
) {
  return z
    .string()
    .optional()
    .superRefine((value, ctx) => {
      if (!value) return
      const err = checkNewPassword(value)
      if (err) {
        const text = { ...defaultMessages(), ...messages }
        ctx.addIssue({ code: "custom", message: text[err] })
      }
    })
}

/** Schema for existing passwords (login, current_password): enforces presence and max length only. */
export function existingPasswordSchema() {
  return z
    .string()
    .min(1, { message: t("validation.password.enter") })
    .max(MAX_PASSWORD_LENGTH, {
      message: t("validation.password.too_long", { max: MAX_PASSWORD_LENGTH }),
    })
}

/** Trimmed full name schema matching Backend max_length=255. */
export function fullNameSchema(options: { required?: boolean } = {}) {
  if (options.required) {
    return z
      .string()
      .trim()
      .min(1, { message: t("validation.name.required") })
      .max(MAX_FULL_NAME_LENGTH, {
        message: t("validation.name.too_long", { max: MAX_FULL_NAME_LENGTH }),
      })
  }
  return z
    .string()
    .trim()
    .max(MAX_FULL_NAME_LENGTH, {
      message: t("validation.name.too_long", { max: MAX_FULL_NAME_LENGTH }),
    })
    .optional()
}
