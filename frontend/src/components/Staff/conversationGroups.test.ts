/// <reference types="bun" />
import { describe, expect, test } from "bun:test"

import type { ConversationSummary } from "@/client"

import { formatRelative, groupConversations } from "./conversationGroups"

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
      ["Hôm nay", ["a"]],
      ["7 ngày qua", ["b", "c"]],
      ["Cũ hơn", ["d"]],
    ])
  })

  test("leaves out an empty group", () => {
    expect(
      groupConversations([item("d", at(30))], NOW).map((g) => g.label),
    ).toEqual(["Cũ hơn"])
  })

  test("dates read as short relative Vietnamese", () => {
    expect(formatRelative(at(0), NOW)).toBe("vừa xong")
    expect(formatRelative(at(0, 3), NOW)).toBe("3 giờ trước")
    expect(formatRelative(at(2), NOW)).toBe("2 ngày trước")
    expect(formatRelative(at(30), NOW)).toBe("02/11/2026")
  })
})
