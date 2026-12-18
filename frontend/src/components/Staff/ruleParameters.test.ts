import { afterEach, expect, test } from "bun:test"
import { setLocale } from "@/lib/i18n"
import { formatRuleParameters } from "./ruleParameters"

afterEach(() => setLocale("en"))

test("uses the same units for catalog values and assistant values", () => {
  const expected = [
    { key: "PASS_THROUGH_TENTHS", label: "Ratio range", value: "90%–110%" },
    { key: "window_hours", label: "Time window", value: "1 hour" },
    {
      key: "RAPID_FAN_OUT_MIN",
      label: "Minimum",
      value: "5 recipient accounts",
    },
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

  setLocale("vi")
  expect(
    formatRuleParameters({
      PASS_THROUGH_TENTHS: [9, 11],
      window_hours: 1,
      RAPID_FAN_OUT_MIN: 5,
    }),
  ).toEqual([
    { key: "PASS_THROUGH_TENTHS", label: "Khoảng tỷ lệ", value: "90%–110%" },
    { key: "window_hours", label: "Khung thời gian", value: "1 giờ" },
    { key: "RAPID_FAN_OUT_MIN", label: "Tối thiểu", value: "5 tài khoản nhận" },
  ])
})

test("localizes ratios and hides internal fields", () => {
  expect(
    formatRuleParameters({
      min_share: 0.8,
      group: "Local",
      source_code_ref: "rules.py",
    }),
  ).toEqual([{ key: "min_share", label: "Minimum share", value: "80%" }])
})
