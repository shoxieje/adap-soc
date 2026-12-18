// The assistant's conversation list: groups by age and short relative dates.

import type { ConversationSummary } from "@/client"
import { getLocale, intlLocale, t, tx } from "@/lib/i18n"

const DAY_MS = 24 * 60 * 60 * 1000

export interface ConversationGroup {
  label: string
  items: ConversationSummary[]
}

function startOfDay(t: Date): number {
  return new Date(t.getFullYear(), t.getMonth(), t.getDate()).getTime()
}

/** "Today", "Last 7 days", "Older", each kept in the given (newest first) order. */
export function groupConversations(
  conversations: readonly ConversationSummary[],
  now: Date,
): ConversationGroup[] {
  const today = startOfDay(now)
  const groups: ConversationGroup[] = [
    { label: tx("Today", "Hôm nay"), items: [] },
    { label: tx("Last 7 days", "7 ngày qua"), items: [] },
    { label: tx("Older", "Cũ hơn"), items: [] },
  ]
  for (const c of conversations) {
    const at = new Date(c.updated_at).getTime()
    const index = at >= today ? 0 : at >= today - 7 * DAY_MS ? 1 : 2
    groups[index].items.push(c)
  }
  return groups.filter((g) => g.items.length > 0)
}

/** "just now", "5 min ago", "3 hr ago", "2 days ago", or the date. */
export function formatRelative(iso: string, now: Date): string {
  const seconds = Math.max(0, (now.getTime() - new Date(iso).getTime()) / 1000)
  if (seconds < 60) return t("time.just_now")
  if (seconds < 3600)
    return t("time.minutes_ago", { n: Math.floor(seconds / 60) })
  if (seconds < 86400)
    return t("time.hours_ago", { n: Math.floor(seconds / 3600) })
  if (seconds < 7 * 86400)
    return t("time.days_ago", { n: Math.floor(seconds / 86400) })
  if (getLocale() === "vi") {
    return new Date(iso).toLocaleDateString(intlLocale(), {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    })
  }
  return new Date(iso).toLocaleDateString(intlLocale(), {
    month: "short",
    day: "numeric",
    year: "numeric",
  })
}
