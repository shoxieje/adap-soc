/// <reference types="bun" />
import { describe, expect, test } from "bun:test"

import { amlScore, moneyShort, ms, tokens, usd } from "./format"

describe("usd", () => {
  test("returns em-dash for null or undefined cost", () => {
    expect(usd(null)).toBe("—")
    expect(usd(undefined)).toBe("—")
  })

  test("uses four decimals under $1", () => {
    expect(usd(0.000236)).toBe("$0,000236")
    expect(usd(0)).toBe("$0,000000")
    expect(usd(0.999999)).toBe("$0,999999")
  })

  test("uses two decimals at or above $1", () => {
    expect(usd(1)).toBe("$1,00")
    expect(usd(12.345)).toBe("$12,35")
    expect(usd(1234.5)).toBe("$1.234,50")
  })
})

describe("tokens", () => {
  test("returns em-dash when zero and formatted count when positive", () => {
    expect(tokens(0)).toBe("—")
    expect(tokens(1500)).toBe("1.500")
  })
})

describe("ms", () => {
  test("formats sub-second values in ms", () => {
    expect(ms(820)).toBe("820 ms")
    expect(ms(42.4)).toBe("42 ms")
  })

  test("formats seconds with Vietnamese decimal separator", () => {
    expect(ms(3100)).toBe("3,1 s")
    expect(ms(1000)).toBe("1 s")
  })
})

describe("moneyShort", () => {
  test("formats compact USD amounts and falls back to VND for mock data", () => {
    expect(moneyShort(250, "USD")).toBe("$250")
    expect(moneyShort(18500, "USD")).toBe("$18,5K")
    expect(moneyShort(1_500_000, "USD")).toBe("$1,5M")
    expect(moneyShort(5_000_000, "VND")).toBe("5 tr")
  })
})

describe("amlScore", () => {
  test("rounds down, so a model score never reads as a certain 1.000", () => {
    expect(amlScore(0.999582827091217)).toBe("0.999")
    expect(amlScore(0.0529)).toBe("0.052")
    expect(amlScore(1)).toBe("1.000")
  })
})
