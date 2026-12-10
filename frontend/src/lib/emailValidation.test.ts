import { describe, expect, test } from "bun:test"

import { checkEmail, emailSchema } from "./emailValidation"

describe("emailValidation", () => {
  test("accepts and normalizes valid emails", () => {
    const schema = emailSchema()
    expect(schema.parse("  Nguyen.Vu@Gmail.COM  ")).toBe("nguyen.vu@gmail.com")
    expect(schema.parse("student@vinuni.edu.vn")).toBe("student@vinuni.edu.vn")
    expect(schema.parse("reviewer.one+aml@bank.vn")).toBe(
      "reviewer.one+aml@bank.vn",
    )
    expect(schema.parse("khach@example.com")).toBe("khach@example.com")
    expect(schema.parse("ops@sub.company.co.uk")).toBe("ops@sub.company.co.uk")
  })

  test("rejects fake, typo, single-char domain, and invalid TLD emails", () => {
    expect(checkEmail("aaaaaaaaaaa@g.cam")).toBe("typo_domain")
    expect(checkEmail("user@g.com")).toBe("typo_domain")
    expect(checkEmail("user@a.vn")).toBe("invalid_domain")
    expect(checkEmail("user@domain.cam")).toBe("invalid_tld")
    expect(checkEmail("user@domain.con")).toBe("invalid_tld")
    expect(checkEmail("user@gamil.com")).toBe("typo_domain")
    expect(checkEmail("user@gmial.com")).toBe("typo_domain")
    expect(checkEmail("user@gmail.co")).toBe("typo_domain")
    expect(checkEmail("user@mailinator.com")).toBe("disposable_domain")
    expect(checkEmail("probe@example.invalid")).toBe("invalid_tld")
    expect(checkEmail("a..b@gmail.com")).toBe("invalid_format")
    expect(checkEmail("not-an-email")).toBe("invalid_format")
    expect(checkEmail(`${"a".repeat(65)}@gmail.com`)).toBe("too_long")
    expect(checkEmail(`${"a".repeat(60)}@${"b".repeat(200)}.com`)).toBe(
      "too_long",
    )

    const schema = emailSchema()
    expect(schema.safeParse("aaaaaaaaaaa@g.cam").success).toBe(false)
  })
})
