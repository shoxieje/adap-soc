import { describe, expect, test } from "bun:test"

import {
  checkNewPassword,
  existingPasswordSchema,
  fullNameSchema,
  newPasswordSchema,
  optionalNewPasswordSchema,
} from "./passwordValidation"

describe("passwordValidation", () => {
  test("accepts strong passwords up to 128 chars", () => {
    const schema = newPasswordSchema()
    expect(schema.safeParse("StrongPass1").success).toBe(true)
    expect(schema.safeParse("VnEkyc2026!").success).toBe(true)
    expect(schema.safeParse(`Aa1${"x".repeat(125)}`).success).toBe(true)
  })

  test("rejects whitespace-only, edge-space, weak, and over-length passwords", () => {
    expect(checkNewPassword("")).toBe("required")
    expect(checkNewPassword("        ")).toBe("required")
    expect(checkNewPassword(" StrongPass1")).toBe("edge_whitespace")
    expect(checkNewPassword("StrongPass1 ")).toBe("edge_whitespace")
    expect(checkNewPassword("Short1A")).toBe("too_short")
    expect(checkNewPassword(`Aa1${"x".repeat(126)}`)).toBe("too_long")
    expect(checkNewPassword("12345678")).toBe("too_common")
    expect(checkNewPassword("aaaaaaaa")).toBe("too_common")
    expect(checkNewPassword("Password123")).toBe("too_common")
    expect(checkNewPassword("passwordonly")).toBe("weak_complexity")
    expect(checkNewPassword("ALLUPPER123")).toBe("weak_complexity")
    expect(checkNewPassword("NoDigitsHere")).toBe("weak_complexity")
    expect(checkNewPassword("Strong\nPass1")).toBe("control_char")
  })

  test("optional password schema allows empty string and enforces strength otherwise", () => {
    const schema = optionalNewPasswordSchema()
    expect(schema.safeParse("").success).toBe(true)
    expect(schema.safeParse(undefined).success).toBe(true)
    expect(schema.safeParse("StrongPass1").success).toBe(true)
    expect(schema.safeParse("        ").success).toBe(false)
    expect(schema.safeParse("12345678").success).toBe(false)
  })

  test("existing password allows legacy passwords up to 128 chars", () => {
    const schema = existingPasswordSchema()
    expect(schema.safeParse("changethis").success).toBe(true)
    expect(schema.safeParse("").success).toBe(false)
    expect(schema.safeParse("x".repeat(129)).success).toBe(false)
  })

  test("fullNameSchema trims whitespace and enforces max 255", () => {
    const req = fullNameSchema({ required: true })
    expect(req.parse("  Nguyễn Văn A  ")).toBe("Nguyễn Văn A")
    expect(req.safeParse("   ").success).toBe(false)
    expect(req.safeParse("a".repeat(256)).success).toBe(false)

    const opt = fullNameSchema({ required: false })
    expect(opt.parse("  Nguyễn Thị Thanh Phương Quyên  ")).toBe(
      "Nguyễn Thị Thanh Phương Quyên",
    )
    expect(opt.safeParse("a".repeat(256)).success).toBe(false)
  })
})
