/// <reference types="bun" />
import { afterEach, describe, expect, test } from "bun:test"

import type { ConversationSummary } from "@/client"
import { setLocale } from "@/lib/i18n"

import { formatRelative, groupConversations } from "./conversationGroups"

afterEach(() => setLocale("en"))

const NOW = new Date(2026, 11, 2, 15, 0)
const at = (days: number, hours = 0) =>
  new Date(NOW.getTime() - (days * 24 + hours) * 3600_000).toISOString()
const item = (id: string, updated_at: string): ConversationSummary => ({
  id,
  title: id,
  updated_at,
  turn_count: 1,
})

describe("conversation list", () => {
  test("groups by today, the last 7 days and older, keeping the order", () => {
    const groups = groupConversations(
      [
        item("a", at(0, 1)),
        item("b", at(0, 16)), // 23:00 yesterday
        item("c", at(6)),
        item("d", at(30)),
      ],
      NOW,
    )
    expect(groups.map((g) => [g.label, g.items.map((c) => c.id)])).toEqual([
      ["Today", ["a"]],
      ["Last 7 days", ["b", "c"]],
      ["Older", ["d"]],
    ])
  })

  test("leaves out an empty group", () => {
    expect(
      groupConversations([item("d", at(30))], NOW).map((g) => g.label),
    ).toEqual(["Older"])
  })

  test("dates read as short relative English by default and Vietnamese when switched", () => {
    expect(formatRelative(at(0), NOW)).toBe("just now")
    expect(formatRelative(at(0, 3), NOW)).toBe("3 hr ago")
    expect(formatRelative(at(2), NOW)).toBe("2 days ago")
    expect(formatRelative(at(30), NOW)).toBe("Nov 2, 2026")

    setLocale("vi")
    expect(
      groupConversations([item("a", at(0, 1)), item("d", at(30))], NOW).map(
        (g) => g.label,
      ),
    ).toEqual(["Hôm nay", "Cũ hơn"])
    expect(formatRelative(at(0), NOW)).toBe("vừa xong")
    expect(formatRelative(at(0, 3), NOW)).toBe("3 giờ trước")
    expect(formatRelative(at(2), NOW)).toBe("2 ngày trước")
    expect(formatRelative(at(30), NOW)).toBe("02/11/2026")
  })
})
