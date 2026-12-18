// The assistant's stored conversations in mock mode, in the shapes of
// `/api/v1/assistant/conversations`. Kept in localStorage so a reload, back and a pasted link
// work as with the real API; each reviewer sees only their own.

import type {
  ChatFeedbackRequest,
  ChatRequest,
  ChatResponse,
  Conversation,
  ConversationList,
  ConversationSummary,
} from "@/client"
import { tx } from "@/lib/i18n"
import { mockChatAnswer } from "./assistant"

interface StoredConversation extends Conversation {
  owner: string
  updated_at: string
}

const KEY = "mock-assistant-conversations"
const TITLE_MAX = 80
const DAY_MS = 24 * 60 * 60 * 1000

function load(): StoredConversation[] {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "[]") as StoredConversation[]
  } catch {
    return []
  }
}

function save(rows: StoredConversation[]) {
  localStorage.setItem(KEY, JSON.stringify(rows))
}

/** The question on one line, cut at a word, as the backend's fallback title. */
function titleOf(question: string): string {
  const line = question.split(/\s+/).filter(Boolean).join(" ")
  if (line.length <= TITLE_MAX) return line
  const cut = line.slice(0, TITLE_MAX - 1)
  const space = cut.lastIndexOf(" ")
  return `${space > 0 ? cut.slice(0, space) : cut}…`
}

const summary = (row: StoredConversation): ConversationSummary => ({
  id: row.id,
  title: row.title,
  updated_at: row.updated_at,
  turn_count: row.turns.length,
})

// Two older conversations per reviewer, so the history shows its groups on a fresh mock.
function seed(owner: string, rows: StoredConversation[]) {
  if (rows.some((row) => row.owner === owner)) return rows
  const older = [
    {
      query: tx(
        "Explain the PASS_THROUGH rule",
        "Giải thích quy chuẩn PASS_THROUGH",
      ),
      ageDays: 3,
    },
    { query: tx("What is smurfing?", "Smurfing là gì?"), ageDays: 21 },
  ]
  return [
    ...rows,
    ...older.map(({ query, ageDays }) => {
      const id = crypto.randomUUID()
      return {
        owner,
        id,
        title: titleOf(query),
        updated_at: new Date(Date.now() - ageDays * DAY_MS).toISOString(),
        turns: [
          {
            question: query,
            response: mockChatAnswer({ session_id: id, query }),
          },
        ],
      }
    }),
  ]
}

export function mockListConversations(owner: string): ConversationList {
  const rows = seed(owner, load())
  save(rows)
  return {
    conversations: rows
      .filter((row) => row.owner === owner)
      .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
      .map(summary),
  }
}

export function mockReadConversation(
  owner: string,
  id: string,
): Conversation | undefined {
  const row = load().find((r) => r.owner === owner && r.id === id)
  return row && { id: row.id, title: row.title, turns: row.turns }
}

export function mockRecordTurn(
  owner: string,
  req: ChatRequest,
  response: ChatResponse,
) {
  const rows = load()
  const now = new Date().toISOString()
  const row = rows.find((r) => r.owner === owner && r.id === req.session_id)
  const turn = { question: req.query, response }
  if (row) {
    row.turns.push(turn)
    row.updated_at = now
  } else {
    rows.push({
      owner,
      id: req.session_id,
      title: titleOf(req.query),
      updated_at: now,
      turns: [turn],
    })
  }
  save(rows)
}

export function mockRecordFeedback(owner: string, req: ChatFeedbackRequest) {
  const rows = load()
  for (const row of rows) {
    if (row.owner !== owner) continue
    for (const turn of row.turns) {
      if (turn.response.message_id === req.message_id) {
        turn.feedback = { rating: req.rating, comment: req.comment ?? null }
      }
    }
  }
  save(rows)
}

export function mockRenameConversation(
  owner: string,
  id: string,
  title: string,
): ConversationSummary | undefined {
  const rows = load()
  const row = rows.find((r) => r.owner === owner && r.id === id)
  if (!row) return undefined
  row.title = title.split(/\s+/).filter(Boolean).join(" ")
  save(rows)
  return summary(row)
}

export function mockDeleteConversation(owner: string, id: string): boolean {
  const rows = load()
  const kept = rows.filter((r) => !(r.owner === owner && r.id === id))
  save(kept)
  return kept.length < rows.length
}
