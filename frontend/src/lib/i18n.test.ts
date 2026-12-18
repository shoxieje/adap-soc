/// <reference types="bun" />
import { afterEach, describe, expect, test } from "bun:test"

import {
  getLocale,
  intlLocale,
  localizedRecord,
  setLocale,
  t,
  tx,
} from "./i18n"

afterEach(() => {
  setLocale("en")
})

describe("i18n", () => {
  test("defaults to English and formats intl locale", () => {
    expect(getLocale()).toBe("en")
    expect(intlLocale()).toBe("en-US")
    expect(t("nav.aml")).toBe("AML")
    expect(t("nav.onboarding")).toBe("Onboarding")
    expect(tx("Hello", "Xin chào")).toBe("Hello")
  })

  test("switches to Vietnamese and back cleanly", () => {
    setLocale("vi")
    expect(getLocale()).toBe("vi")
    expect(intlLocale()).toBe("vi-VN")
    expect(t("nav.aml")).toBe("Rửa tiền")
    expect(tx("Hello", "Xin chào")).toBe("Xin chào")

    setLocale("en")
    expect(t("nav.aml")).toBe("AML")
  })

  test("interpolates variables in messages", () => {
    expect(t("validation.password.too_short", { min: 8 })).toBe(
      "Password must be at least 8 characters",
    )
    expect(t("time.minutes_ago", { n: 5 })).toBe("5 min ago")
    setLocale("vi")
    expect(t("time.minutes_ago", { n: 5 })).toBe("5 phút trước")
  })

  test("localizedRecord reflects locale changes dynamically", () => {
    const rec = localizedRecord({
      approve: ["Approve", "Duyệt"],
      reject: ["Reject", "Từ chối"],
    })
    expect(rec.approve).toBe("Approve")
    expect(Object.keys(rec)).toEqual(["approve", "reject"])
    setLocale("vi")
    expect(rec.approve).toBe("Duyệt")
  })
})
