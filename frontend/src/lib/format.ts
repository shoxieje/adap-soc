// Numbers and times as Vietnamese readers expect them.

const VND = new Intl.NumberFormat("vi-VN")

/** 5000000 → "5.000.000 ₫" */
export const vnd = (n: number) => `${VND.format(Math.round(n))} ₫`

/** An amount in its own currency: VND as "5.000.000 ₫", anything else as "17.700 USD" or
 * "17.700,05 USD" (cents only when there are any). */
export const money = (n: number, currency?: string) => {
  if (!currency || currency === "VND") return vnd(n)
  const cents = Math.round(n * 100) % 100 !== 0 ? 2 : 0
  return `${n.toLocaleString("vi-VN", { minimumFractionDigits: cents, maximumFractionDigits: cents })} ${currency}`
}

/** 5000000 → "5 tr", for tight spaces such as graph labels. */
export const vndShort = (n: number) =>
  n >= 1e9
    ? `${(n / 1e9).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} tỷ`
    : n >= 1e6
      ? `${(n / 1e6).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} tr`
      : `${Math.round(n / 1e3)} k`

/** Compact amount for graph labels: "$18,5K" in USD, "5 tr" in VND. */
export const moneyShort = (n: number, currency?: string) => {
  if (currency === "USD") {
    if (n >= 1e9)
      return `$${(n / 1e9).toLocaleString("vi-VN", { maximumFractionDigits: 1 })}B`
    if (n >= 1e6)
      return `$${(n / 1e6).toLocaleString("vi-VN", { maximumFractionDigits: 1 })}M`
    if (n >= 1e3)
      return `$${(n / 1e3).toLocaleString("vi-VN", { maximumFractionDigits: 1 })}K`
    return `$${Math.round(n).toLocaleString("vi-VN")}`
  }
  return vndShort(n)
}

/** "0123456789" → "0123 456 789"; an IBM AML id ("001/800042CB0") stays as it is. */
export const accountNumber = (n: string) =>
  n.includes("/") ? n : n.replace(/(\d{4})(\d{3})(\d+)/, "$1 $2 $3")

export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  })

export const time = (iso: string) =>
  new Date(iso).toLocaleTimeString("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
  })

export const day = (iso: string) =>
  new Date(iso).toLocaleDateString("vi-VN", {
    weekday: "long",
    day: "numeric",
    month: "numeric",
  })

/** "3 phút trước", "2 giờ trước", "hôm qua" */
export function ago(iso: string, now = Date.now()) {
  const m = Math.round((now - new Date(iso).getTime()) / 60_000)
  if (m < 1) return "vừa xong"
  if (m < 60) return `${m} phút trước`
  const h = Math.round(m / 60)
  if (h < 24) return `${h} giờ trước`
  const d = Math.round(h / 24)
  return d === 1 ? "hôm qua" : `${d} ngày trước`
}

/** A score or threshold with the Vietnamese decimal comma, so it never reads as a thousands
 * figure: 0.9996 → "0,999" (3 digits, never rounds up to certainty), 0.87 → "0,87"; null → "–". */
export function score(n: number | null | undefined, digits = 2) {
  if (n === null || n === undefined) return "–"
  const step = 10 ** digits
  const shown = n < 1 && Math.round(n * step) >= step ? (step - 1) / step : n
  return shown.toLocaleString("vi-VN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
}

/** "$0,000902 · 2 lượt chưa có giá": the priced sum, and the calls no price covers. */
export const cost = (n: number | null | undefined, unpriced?: number) =>
  unpriced ? `${usd(n)} · ${unpriced} lượt chưa có giá` : usd(n)

/** LLM cost: 0.000236 → "$0,000236", 12.345 → "$12,35", null → "—" */
export const usd = (n: number | null | undefined) => {
  if (n === null || n === undefined) return "—"
  if (n === 0) return "$0"
  const d = Math.abs(n) < 1 ? 6 : 2
  return `$${n.toLocaleString("vi-VN", { minimumFractionDigits: d, maximumFractionDigits: d })}`
}

/** 0 → "—", 1500 → "1.500" */
export const tokens = (n: number) => (n > 0 ? n.toLocaleString("vi-VN") : "—")

/** 820 → "820 ms", 3100 → "3,1 s" */
export const ms = (n: number) =>
  n < 1000
    ? `${Math.round(n)} ms`
    : `${(n / 1000).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} s`

const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/

/** Format an ISO `YYYY-MM-DD` date into Vietnamese `dd/mm/yyyy`. */
export function formatIsoDay(iso: string): string {
  const m = iso.match(ISO_DATE)
  return m ? `${m[3]}/${m[2]}/${m[1]}` : iso
}
