// The assistant's conversation list: groups by age and short relative dates.

import type { ConversationSummary } from "@/client"

const DAY_MS = 24 * 60 * 60 * 1000

export interface ConversationGroup {
  label: string
  items: ConversationSummary[]
}

function startOfDay(t: Date): number {
  return new Date(t.getFullYear(), t.getMonth(), t.getDate()).getTime()
}

/** "Hôm nay", "7 ngày qua", "Cũ hơn", each kept in the given (newest first) order. */
export function groupConversations(
  conversations: readonly ConversationSummary[],
  now: Date,
): ConversationGroup[] {
  const today = startOfDay(now)
  const groups: ConversationGroup[] = [
    { label: "Hôm nay", items: [] },
    { label: "7 ngày qua", items: [] },
    { label: "Cũ hơn", items: [] },
  ]
  for (const c of conversations) {
    const at = new Date(c.updated_at).getTime()
    const index = at >= today ? 0 : at >= today - 7 * DAY_MS ? 1 : 2
    groups[index].items.push(c)
  }
  return groups.filter((g) => g.items.length > 0)
}

/** "vừa xong", "5 phút trước", "3 giờ trước", "2 ngày trước", or the date. */
export function formatRelative(iso: string, now: Date): string {
  const seconds = Math.max(0, (now.getTime() - new Date(iso).getTime()) / 1000)
  if (seconds < 60) return "vừa xong"
  if (seconds < 3600) return `${Math.floor(seconds / 60)} phút trước`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} giờ trước`
  if (seconds < 7 * 86400) return `${Math.floor(seconds / 86400)} ngày trước`
  return new Date(iso).toLocaleDateString("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  })
}
