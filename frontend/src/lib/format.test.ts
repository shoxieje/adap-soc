/// <reference types="bun" />
import { afterEach, describe, expect, test } from "bun:test"

import { moneyShort, ms, score, tokens, usd } from "./format"
import { setLocale } from "./i18n"

afterEach(() => {
  setLocale("en")
})

describe("usd", () => {
  test("returns em-dash for null or undefined cost", () => {
    expect(usd(null)).toBe("—")
    expect(usd(undefined)).toBe("—")
  })

  test("uses six decimals under $1", () => {
    expect(usd(0.000236)).toBe("$0.000236")
    expect(usd(0)).toBe("$0")
    expect(usd(0.999999)).toBe("$0.999999")
  })

  test("uses two decimals at or above $1", () => {
    expect(usd(1)).toBe("$1.00")
    expect(usd(12.345)).toBe("$12.35")
    expect(usd(1234.5)).toBe("$1,234.50")
  })
})

describe("tokens", () => {
  test("returns em-dash when zero and formatted count when positive", () => {
    expect(tokens(0)).toBe("—")
    expect(tokens(1500)).toBe("1,500")
  })
})

describe("ms", () => {
  test("formats sub-second values in ms", () => {
    expect(ms(820)).toBe("820 ms")
    expect(ms(42.4)).toBe("42 ms")
  })

  test("formats seconds for active locale", () => {
    expect(ms(3100)).toBe("3.1 s")
    expect(ms(1000)).toBe("1 s")
    setLocale("vi")
    expect(ms(3100)).toBe("3,1 s")
  })
})

describe("moneyShort", () => {
  test("formats compact USD amounts and falls back to VND", () => {
    expect(moneyShort(250, "USD")).toBe("$250")
    expect(moneyShort(18500, "USD")).toBe("$18.5K")
    expect(moneyShort(1_500_000, "USD")).toBe("$1.5M")
    expect(moneyShort(5_000_000, "VND")).toBe("5M ₫")
    setLocale("vi")
    expect(moneyShort(5_000_000, "VND")).toBe("5 tr")
  })
})

describe("score", () => {
  test("uses fixed digits without rounding <1 up to 1", () => {
    expect(score(0.87)).toBe("0.87")
    expect(score(0.9996, 3)).toBe("0.999")
    expect(score(1, 3)).toBe("1.000")
    expect(score(0.996)).toBe("0.99")
    expect(score(0.0529, 3)).toBe("0.053")
    expect(score(0.5, 3)).toBe("0.500")
  })

  test("returns a dash when there is no score", () => {
    expect(score(null)).toBe("–")
    expect(score(undefined, 3)).toBe("–")
  })
})
