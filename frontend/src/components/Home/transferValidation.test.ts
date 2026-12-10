import { describe, expect, test } from "bun:test"

import {
  canSubmitAmount,
  isSelfAccount,
  MAX_ACCOUNT_DIGITS,
  MAX_TRANSFER_AMOUNT,
  normalizeAccountDigits,
  parseTransferAmount,
} from "./transferValidation"

describe("transferValidation", () => {
  test("detects self-transfer regardless of spacing", () => {
    expect(isSelfAccount("1234567890", "1234 567 890")).toBe(true)
    expect(isSelfAccount("1234567890", "1234567890")).toBe(true)
    expect(isSelfAccount("1234567891", "1234 567 890")).toBe(false)
    expect(isSelfAccount("", "1234567890")).toBe(false)
  })

  test("caps account number digits to MAX_ACCOUNT_DIGITS", () => {
    expect(normalizeAccountDigits("1234 567 890")).toBe("1234567890")
    expect(normalizeAccountDigits("9".repeat(40))).toHaveLength(
      MAX_ACCOUNT_DIGITS,
    )
    expect(normalizeAccountDigits("abc-123-def")).toBe("123")
  })

  test("parses safe integer amounts and flags precision overflow (>=16 digits)", () => {
    expect(parseTransferAmount("")).toEqual({
      value: 0,
      digits: "",
      overflow: false,
    })
    expect(parseTransferAmount("000500.000")).toEqual({
      value: 500000,
      digits: "500000",
      overflow: false,
    })
    const maxParsed = parseTransferAmount(String(MAX_TRANSFER_AMOUNT))
    expect(maxParsed.overflow).toBe(false)
    expect(Number.isSafeInteger(maxParsed.value)).toBe(true)
    expect(maxParsed.value).toBe(MAX_TRANSFER_AMOUNT)

    // 16+ digits (> MAX_SAFE_INTEGER risk) must be flagged as overflow
    const huge = parseTransferAmount("90071992547409931234")
    expect(huge.overflow).toBe(true)
    expect(canSubmitAmount(huge, Number.MAX_SAFE_INTEGER)).toBe(false)
  })

  test("validates amount against balance", () => {
    expect(canSubmitAmount(parseTransferAmount("0"), 1_000_000)).toBe(false)
    expect(canSubmitAmount(parseTransferAmount("500000"), 1_000_000)).toBe(true)
    expect(canSubmitAmount(parseTransferAmount("1000001"), 1_000_000)).toBe(
      false,
    )
  })
})
