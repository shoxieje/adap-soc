/// <reference types="bun" />
import { describe, expect, test } from "bun:test"

import { attrLabel, attrValue, spanLabel } from "./labels"

describe("spanLabel", () => {
  test("maps backend event names to Vietnamese labels", () => {
    expect(spanLabel("onboarding.run")).toBe("Kiểm tra hồ sơ")
    expect(spanLabel("replay.day")).toBe("Chấm điểm một ngày giao dịch")
    expect(spanLabel("replay.window")).toBe("Chấm điểm một ngày giao dịch")
    expect(spanLabel("planner.step")).toBe("Lập kế hoạch kiểm tra")
    expect(spanLabel("llm.call")).toBe("Gọi mô hình ngôn ngữ")
    expect(spanLabel("investigator.wording")).toBe("AI viết lại ghi chú")
    expect(spanLabel("review.decided")).toBe("Người duyệt quyết định")
  })

  test("maps check.run using attrs.check", () => {
    expect(spanLabel("check.run", { check: "face_match" })).toBe(
      "Khớp khuôn mặt",
    )
    expect(spanLabel("check.run", { check: "quality_gate" })).toBe(
      "Chất lượng giấy tờ",
    )
  })

  test("maps tool.call using attrs.tool", () => {
    expect(spanLabel("tool.call", { tool: "window" })).toBe(
      "Công cụ: khung thời gian",
    )
    expect(spanLabel("tool.call", { tool: "account_summary" })).toBe(
      "Công cụ: tóm tắt tài khoản",
    )
    expect(spanLabel("tool.call", { tool: "amount_totals" })).toBe(
      "Công cụ: tổng tiền",
    )
    expect(spanLabel("tool.call", { tool: "related_accounts" })).toBe(
      "Công cụ: tài khoản liên quan",
    )
    expect(spanLabel("tool.call", { tool: "reasons" })).toBe("Công cụ: lý do")
  })
})

describe("attrLabel and attrValue", () => {
  test("translates span attribute keys and known values into Vietnamese", () => {
    expect(attrLabel("check")).toBe("Kiểm tra")
    expect(attrLabel("case_id")).toBe("Mã hồ sơ")
    expect(attrLabel("unknown_key")).toBe("unknown_key")

    expect(attrValue("check", "face_match")).toBe("Khớp khuôn mặt")
    expect(attrValue("tool", "window")).toBe("Công cụ: khung thời gian")
    expect(attrValue("outcome", "GREEN")).toBe("Xanh")
    expect(attrValue("outcome", "retake")).toBe("Chụp lại thẻ")
    expect(attrValue("outcome", "blocked")).toBe("Bị chặn")
    expect(attrValue("status", "grey")).toBe("Cần xem")
    expect(attrValue("alerts", 3)).toBe("3")
  })
})
