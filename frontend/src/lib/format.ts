// Numbers and times as Vietnamese readers expect them.

const VND = new Intl.NumberFormat("vi-VN")

/** 5000000 → "5.000.000 ₫" */
export const vnd = (n: number) => `${VND.format(Math.round(n))} ₫`

/** An amount in its own currency: VND as "5.000.000 ₫", anything else as "17.700,00 USD". */
export const money = (n: number, currency?: string) =>
  !currency || currency === "VND"
    ? vnd(n)
    : `${n.toLocaleString("vi-VN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${currency}`

/** 5000000 → "5 tr", for tight spaces such as graph labels. */
export const vndShort = (n: number) =>
  n >= 1e9
    ? `${(n / 1e9).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} tỷ`
    : n >= 1e6
      ? `${(n / 1e6).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} tr`
      : `${Math.round(n / 1e3)} k`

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

export const score = (n: number | null) => (n === null ? "–" : n.toFixed(2))
