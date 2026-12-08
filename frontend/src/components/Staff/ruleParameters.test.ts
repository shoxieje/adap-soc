import { expect, test } from "bun:test"
import { formatRuleParameters } from "./ruleParameters"

test("uses the same units for catalog values and assistant values", () => {
  const expected = [
    { key: "PASS_THROUGH_TENTHS", label: "Khoảng tỷ lệ", value: "90%–110%" },
    { key: "window_hours", label: "Khung thời gian", value: "1 giờ" },
    { key: "RAPID_FAN_OUT_MIN", label: "Tối thiểu", value: "5 tài khoản nhận" },
  ]
  expect(
    formatRuleParameters({
      PASS_THROUGH_TENTHS: [9, 11],
      window_hours: 1,
      RAPID_FAN_OUT_MIN: 5,
    }),
  ).toEqual(expected)
  expect(
    formatRuleParameters([
      { key: "PASS_THROUGH_TENTHS", value: "9, 11" },
      { key: "window_hours", value: "1" },
      { key: "RAPID_FAN_OUT_MIN", value: "5" },
    ]),
  ).toEqual(expected)
})

test("localizes ratios and hides internal fields", () => {
  expect(
    formatRuleParameters({
      min_share: 0.8,
      group: "Local",
      source_code_ref: "rules.py",
    }),
  ).toEqual([{ key: "min_share", label: "Tỷ lệ tối thiểu", value: "80%" }])
})
