/** A rule's parameters as a reviewer reads them: a localized label and a value with its unit.
 * The catalog sends code constants (`PASS_THROUGH_TENTHS: [9, 11]`); the assistant sends the same
 * values as strings. Internal fields (hashes, groups, feature lists, source paths) are not shown. */

import { intlLocale, localizedRecord, tx } from "@/lib/i18n"

export type RuleParameter = { key: string; label: string; value: string }

const HIDDEN = new Set([
  "model_sha256",
  "group",
  "features",
  "source_code_ref",
  "flag",
  "comparison",
])

const fmtNum = (n: number, digits = 4) =>
  new Intl.NumberFormat(intlLocale(), {
    maximumSignificantDigits: digits,
  }).format(n)

const pct = (share: number) => `${fmtNum(share * 100)}%`

type Format = {
  label: () => string
  value: (v: number[], raw: Record<string, unknown>) => string
}

const FORMATS: Record<string, Format> = {
  PASS_THROUGH_TENTHS: {
    label: () => tx("Ratio range", "Khoảng tỷ lệ"),
    value: ([lo, hi]) => `${fmtNum(lo * 10)}%–${fmtNum(hi * 10)}%`,
  },
  window_hours: {
    label: () => tx("Time window", "Khung thời gian"),
    value: ([h]) =>
      tx(`${fmtNum(h)} ${h === 1 ? "hour" : "hours"}`, `${fmtNum(h)} giờ`),
  },
  RAPID_FAN_OUT_MIN: {
    label: () => tx("Minimum", "Tối thiểu"),
    value: ([n]) =>
      tx(
        `${fmtNum(n)} ${n === 1 ? "recipient account" : "recipient accounts"}`,
        `${fmtNum(n)} tài khoản nhận`,
      ),
  },
  RAPID_FAN_IN_MIN: {
    label: () => tx("Minimum", "Tối thiểu"),
    value: ([n]) =>
      tx(
        `${fmtNum(n)} ${n === 1 ? "sender account" : "sender accounts"}`,
        `${fmtNum(n)} tài khoản gửi`,
      ),
  },
  BURST_OUT_MIN: {
    label: () => tx("Minimum", "Tối thiểu"),
    value: ([n]) =>
      tx(
        `${fmtNum(n)} ${n === 1 ? "outgoing transaction" : "outgoing transactions"}`,
        `${fmtNum(n)} giao dịch gửi`,
      ),
  },
  min_share: {
    label: () => tx("Minimum share", "Tỷ lệ tối thiểu"),
    value: ([s]) => pct(s),
  },
  min_counterparties: {
    label: () => tx("Minimum counterparties", "Số đối tác tối thiểu"),
    value: ([n]) =>
      tx(
        `${fmtNum(n)} ${n === 1 ? "account" : "accounts"}`,
        `${fmtNum(n)} tài khoản`,
      ),
  },
  threshold: {
    label: () => tx("Score threshold", "Ngưỡng điểm"),
    value: ([t], raw) => `${raw.comparison === ">=" ? "≥ " : ""}${fmtNum(t)}`,
  },
  PSI_FLAG_THRESHOLD: {
    label: () => tx("Shift threshold", "Ngưỡng độ lệch"),
    value: ([t]) => fmtNum(t),
  },
  DEFAULT_BINS: {
    label: () => tx("Number of score bands", "Số khoảng điểm"),
    value: ([n]) => fmtNum(n),
  },
  HUB: {
    label: () =>
      tx(
        "Exclude highly connected accounts above",
        "Loại tài khoản liên kết dày từ",
      ),
    value: ([n]) =>
      tx(`${fmtNum(n)} ${n === 1 ? "link" : "links"}`, `${fmtNum(n)} liên kết`),
  },
  TOP_FEATURES: {
    label: () => tx("Risk factors shown", "Số lý do hiển thị"),
    value: ([n]) => fmtNum(n),
  },
}

const LABELS: Record<string, string> = localizedRecord({
  model_version: ["Model", "Mô hình"],
  DRIFT_FEATURES: ["Monitored inputs", "Đầu vào theo dõi"],
})

function numbers(v: unknown): number[] | null {
  const parts = Array.isArray(v)
    ? v
    : typeof v === "string"
      ? v.split(",").map((s) => s.trim())
      : [v]
  const out = parts.map((p) => (typeof p === "number" ? p : Number(p)))
  return out.length > 0 && out.every((n) => Number.isFinite(n)) ? out : null
}

function plain(key: string, v: unknown): string {
  if (key === "DRIFT_FEATURES" && Array.isArray(v))
    return tx(`${v.length} inputs`, `${v.length} đầu vào`)
  if (Array.isArray(v)) return v.join(", ")
  return typeof v === "object" && v !== null ? JSON.stringify(v) : String(v)
}

export function formatRuleParameters(
  params: Record<string, unknown> | readonly { key: string; value: string }[],
): RuleParameter[] {
  const raw: Record<string, unknown> = Array.isArray(params)
    ? Object.fromEntries(params.map((p) => [p.key, p.value]))
    : (params as Record<string, unknown>)
  const rows: RuleParameter[] = []
  for (const [key, v] of Object.entries(raw)) {
    if (HIDDEN.has(key)) continue
    const format = FORMATS[key]
    const nums = numbers(v)
    if (format && nums)
      rows.push({
        key,
        label: format.label(),
        value: format.value(nums, raw),
      })
    else rows.push({ key, label: LABELS[key] ?? key, value: plain(key, v) })
  }
  return rows
}
