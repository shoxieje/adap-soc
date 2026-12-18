// Numbers and times formatted for the active locale (English default, Vietnamese supported).

import { getLocale, intlLocale, t } from "./i18n"

/** 5000000 → "5,000,000 ₫" (en) or "5.000.000 ₫" (vi) */
export const vnd = (n: number) =>
  `${new Intl.NumberFormat(intlLocale()).format(Math.round(n))} ₫`

/** An amount in its own currency: VND as "5,000,000 ₫", anything else as "17,700 USD" or
 * "17,700.05 USD" (cents only when there are any). */
export const money = (n: number, currency?: string) => {
  if (!currency || currency === "VND") return vnd(n)
  const cents = Math.round(n * 100) % 100 !== 0 ? 2 : 0
  return `${n.toLocaleString(intlLocale(), { minimumFractionDigits: cents, maximumFractionDigits: cents })} ${currency}`
}

/** Compact VND for tight spaces such as graph labels ("5M VND" / "5 tr"). */
export const vndShort = (n: number) => {
  const loc = intlLocale()
  if (getLocale() === "vi") {
    return n >= 1e9
      ? `${(n / 1e9).toLocaleString(loc, { maximumFractionDigits: 1 })} tỷ`
      : n >= 1e6
        ? `${(n / 1e6).toLocaleString(loc, { maximumFractionDigits: 1 })} tr`
        : `${Math.round(n / 1e3)} k`
  }
  return n >= 1e9
    ? `${(n / 1e9).toLocaleString(loc, { maximumFractionDigits: 1 })}B ₫`
    : n >= 1e6
      ? `${(n / 1e6).toLocaleString(loc, { maximumFractionDigits: 1 })}M ₫`
      : `${Math.round(n / 1e3)}K ₫`
}

/** Compact amount for graph labels: "$18.5K" in USD, "5M ₫" / "5 tr" in VND. */
export const moneyShort = (n: number, currency?: string) => {
  const loc = intlLocale()
  if (currency === "USD") {
    if (n >= 1e9)
      return `$${(n / 1e9).toLocaleString(loc, { maximumFractionDigits: 1 })}B`
    if (n >= 1e6)
      return `$${(n / 1e6).toLocaleString(loc, { maximumFractionDigits: 1 })}M`
    if (n >= 1e3)
      return `$${(n / 1e3).toLocaleString(loc, { maximumFractionDigits: 1 })}K`
    return `$${Math.round(n).toLocaleString(loc)}`
  }
  return vndShort(n)
}

/** "0123456789" → "0123 456 789"; an IBM AML id ("001/800042CB0") stays as it is. */
export const accountNumber = (n: string) =>
  n.includes("/") ? n : n.replace(/(\d{4})(\d{3})(\d+)/, "$1 $2 $3")

export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString(intlLocale(), {
    day: "2-digit",
    month: getLocale() === "en" ? "short" : "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  })

export const time = (iso: string) =>
  new Date(iso).toLocaleTimeString(intlLocale(), {
    hour: "2-digit",
    minute: "2-digit",
  })

export const day = (iso: string) =>
  new Date(iso).toLocaleDateString(intlLocale(), {
    weekday: "long",
    day: "numeric",
    month: getLocale() === "en" ? "short" : "numeric",
  })

/** Relative timestamp: "3 min ago", "2 hr ago", "yesterday" */
export function ago(iso: string, now = Date.now()) {
  const m = Math.round((now - new Date(iso).getTime()) / 60_000)
  if (m < 1) return t("time.just_now")
  if (m < 60) return t("time.minutes_ago", { n: m })
  const h = Math.round(m / 60)
  if (h < 24) return t("time.hours_ago", { n: h })
  const d = Math.round(h / 24)
  return d === 1 ? t("time.yesterday") : t("time.days_ago", { n: d })
}

/** A score or threshold with fixed digits without rounding <1 up to 1:
 * 0.9996 → "0.999" (3 digits), 0.87 → "0.87"; null → "–". */
export function score(n: number | null | undefined, digits = 2) {
  if (n === null || n === undefined) return "–"
  const step = 10 ** digits
  const shown = n < 1 && Math.round(n * step) >= step ? (step - 1) / step : n
  return shown.toLocaleString(intlLocale(), {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
}

/** "$0.000902 · 2 unpriced calls": the priced sum, and the calls no price covers. */
export const cost = (n: number | null | undefined, unpriced?: number) =>
  unpriced
    ? `${usd(n)} · ${t("format.unpriced_calls", { n: unpriced })}`
    : usd(n)

/** LLM cost: 0.000236 → "$0.000236", 12.345 → "$12.35", null → "—" */
export const usd = (n: number | null | undefined) => {
  if (n === null || n === undefined) return "—"
  if (n === 0) return "$0"
  const d = Math.abs(n) < 1 ? 6 : 2
  return `$${n.toLocaleString(intlLocale(), { minimumFractionDigits: d, maximumFractionDigits: d })}`
}

/** 0 → "—", 1500 → "1,500" */
export const tokens = (n: number) =>
  n > 0 ? n.toLocaleString(intlLocale()) : "—"

/** 820 → "820 ms", 3100 → "3.1 s" */
export const ms = (n: number) =>
  n < 1000
    ? `${Math.round(n)} ms`
    : `${(n / 1000).toLocaleString(intlLocale(), { maximumFractionDigits: 1 })} s`

const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/

/** Format an ISO `YYYY-MM-DD` date into locale date ("Sep 7, 2022" in en, "07/09/2022" in vi). */
export function formatIsoDay(iso: string): string {
  const m = iso.match(ISO_DATE)
  if (!m) return iso
  if (getLocale() === "vi") return `${m[3]}/${m[2]}/${m[1]}`
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
  return d.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  })
}
