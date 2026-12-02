import { describe, expect, test } from "bun:test"
import type { LegalNode } from "@/client"
import { provisionOpening, showProvisionSource } from "./lawReader"

const article = {
  kind: "article",
  source_page: 18,
  text: "Các dấu hiệu sau: 1. Có tiền vào và ra nhanh. 2. Có nhiều giao dịch nhỏ.",
} as LegalNode
const clause = {
  kind: "clause",
  label: "Khoản 1",
  source_page: 18,
  text: "Có tiền vào và ra nhanh.",
} as LegalNode

describe("legal provisions", () => {
  test("renders the opening separately from the first numbered child", () => {
    expect(provisionOpening(article, [clause])).toBe("Các dấu hiệu sau:")
    expect(provisionOpening(clause, [])).toBe(clause.text)
  })

  test("offers a second source link only on a different page", () => {
    expect(showProvisionSource(article, undefined)).toBe(true)
    expect(showProvisionSource(clause, 18)).toBe(false)
    expect(showProvisionSource({ ...clause, source_page: 19 }, 18)).toBe(true)
  })
})
