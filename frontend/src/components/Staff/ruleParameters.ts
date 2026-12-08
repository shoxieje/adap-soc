/** A rule's parameters as a reviewer reads them: a Vietnamese label and a value with its unit.
 * The catalog sends code constants (`PASS_THROUGH_TENTHS: [9, 11]`); the assistant sends the same
 * values as strings. Internal fields (hashes, groups, feature lists, source paths) are not shown. */

export type RuleParameter = { key: string; label: string; value: string }

const HIDDEN = new Set([
  "model_sha256",
  "group",
  "features",
  "source_code_ref",
  "flag",
  "comparison",
])

const vn = (n: number, digits = 4) =>
  new Intl.NumberFormat("vi-VN", { maximumSignificantDigits: digits }).format(n)

const pct = (share: number) => `${vn(share * 100)}%`

type Format = {
  label: string
  value: (v: number[], raw: Record<string, unknown>) => string
}

const FORMATS: Record<string, Format> = {
  PASS_THROUGH_TENTHS: {
    label: "Khoảng tỷ lệ",
    value: ([lo, hi]) => `${vn(lo * 10)}%–${vn(hi * 10)}%`,
  },
  window_hours: { label: "Khung thời gian", value: ([h]) => `${vn(h)} giờ` },
  RAPID_FAN_OUT_MIN: {
    label: "Tối thiểu",
    value: ([n]) => `${vn(n)} tài khoản nhận`,
  },
  RAPID_FAN_IN_MIN: {
    label: "Tối thiểu",
    value: ([n]) => `${vn(n)} tài khoản gửi`,
  },
  BURST_OUT_MIN: {
    label: "Tối thiểu",
    value: ([n]) => `${vn(n)} giao dịch gửi`,
  },
  min_share: { label: "Tỷ lệ tối thiểu", value: ([s]) => pct(s) },
  min_counterparties: {
    label: "Số đối tác tối thiểu",
    value: ([n]) => `${vn(n)} tài khoản`,
  },
  threshold: {
    label: "Ngưỡng điểm",
    value: ([t], raw) => `${raw.comparison === ">=" ? "≥ " : ""}${vn(t)}`,
  },
  PSI_FLAG_THRESHOLD: { label: "Ngưỡng PSI", value: ([t]) => vn(t) },
  DEFAULT_BINS: { label: "Số khoảng chia", value: ([n]) => vn(n) },
  HUB: {
    label: "Loại tài khoản trung tâm từ",
    value: ([n]) => `${vn(n)} liên kết`,
  },
  TOP_FEATURES: { label: "Số lý do hiển thị", value: ([n]) => vn(n) },
}

const LABELS: Record<string, string> = {
  model_version: "Mô hình",
  DRIFT_FEATURES: "Đặc trưng theo dõi",
}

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
    return `${v.length} đặc trưng`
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
      rows.push({ key, label: format.label, value: format.value(nums, raw) })
    else rows.push({ key, label: LABELS[key] ?? key, value: plain(key, v) })
  }
  return rows
}
