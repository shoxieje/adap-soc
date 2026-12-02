import { useMutation, useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { isAxiosError } from "axios"
import { Plus } from "lucide-react"
import { useCallback, useEffect, useRef, useState } from "react"
import { z } from "zod"

import { getCopilotContext, sendChatMessage } from "@/api/ekyc"
import type { ChatResponse } from "@/client"
import { ChatBlockView } from "@/components/Staff/CopilotBlocks"
import {
  CopilotComposer,
  MAX_QUERY_LENGTH,
} from "@/components/Staff/CopilotComposer"
import { CopilotMarkdown } from "@/components/Staff/CopilotMarkdown"
import {
  type ChatFeedbackRating,
  CopilotTurnActions,
  type SavedFeedback,
} from "@/components/Staff/CopilotTurnActions"
import { CopilotWorkLine } from "@/components/Staff/CopilotWorkLine"
import {
  buildSuggestions,
  formatContextLine,
  formatScopeSummary,
} from "@/components/Staff/copilotState"
import { AI_LABEL } from "@/components/Staff/labels"
import { Button } from "@/components/ui/button"
import { requireApp } from "@/lib/role"

export const Route = createFileRoute("/_layout/copilot")({
  component: CopilotWorkbench,
  beforeLoad: requireApp("staff"),
  validateSearch: z.object({ q: z.string().optional() }),
  head: () => ({ meta: [{ title: "Trợ lý AML · Agentic KYC/AML" }] }),
})

interface ChatTurn {
  id: string
  role: "user" | "assistant"
  content: string
  response?: ChatResponse
  feedback?: SavedFeedback
}

function failureText(error: unknown): string {
  const status = isAxiosError(error) ? error.response?.status : undefined
  if (status === 401 || status === 403) {
    return "Phiên đăng nhập đã hết hạn hoặc bạn không có quyền dùng Trợ lý AML."
  }
  if (status === 409) {
    return "Một câu hỏi khác trong cuộc trò chuyện này vừa được xử lý. Vui lòng thử lại."
  }
  if (status === 422) {
    return "Câu hỏi quá dài (tối đa 2.000 ký tự). Vui lòng rút ngắn rồi gửi lại."
  }
  return "Chưa trả lời được yêu cầu này. Vui lòng thử lại."
}

function CopilotWorkbench() {
  const { q } = Route.useSearch()
  const navigate = Route.useNavigate()
  const [sessionId, setSessionId] = useState(() => crypto.randomUUID())
  const sessionRef = useRef(sessionId)
  const [turns, setTurns] = useState<ChatTurn[]>([])
  const [draft, setDraft] = useState("")
  const [pendingSince, setPendingSince] = useState<number | null>(null)
  const handledQuery = useRef<string | null>(null)
  const scrollEndRef = useRef<HTMLDivElement | null>(null)
  const composerRef = useRef<HTMLTextAreaElement | null>(null)

  const contextQuery = useQuery({
    queryKey: ["copilot-context"],
    queryFn: getCopilotContext,
  })

  const chatMutation = useMutation({
    mutationFn: sendChatMessage,
    onSuccess: (res, sent) => {
      if (sent.session_id !== sessionRef.current) return
      setPendingSince(null)
      setTurns((prev) => [
        ...prev,
        {
          id: res.message_id,
          role: "assistant",
          content: res.answer_markdown,
          response: res,
        },
      ])
    },
    onError: (error, sent) => {
      if (sent.session_id !== sessionRef.current) return
      setPendingSince(null)
      const errId = `err-${crypto.randomUUID()}`
      const errMsg = failureText(error)
      setTurns((prev) => [
        ...prev,
        {
          id: errId,
          role: "assistant",
          content: errMsg,
          response: {
            message_id: errId,
            status: "error",
            answer_markdown: errMsg,
            blocks: [],
            scope: null,
            followups: [],
            citations: [],
            tools_called: [],
            latency_ms: 0,
          },
        },
      ])
    },
  })

  const pending = chatMutation.isPending && pendingSince !== null

  const sendQuery = useCallback(
    (raw: string) => {
      const query = raw.trim()
      if (!query || pending) return
      setTurns((prev) => [
        ...prev,
        { id: `u-${crypto.randomUUID()}`, role: "user", content: query },
      ])
      setDraft("")
      setPendingSince(Date.now())
      chatMutation.mutate({ session_id: sessionRef.current, query })
    },
    [pending, chatMutation],
  )

  const retryLastTurn = useCallback(
    (turnId: string, query: string) => {
      if (pending) return
      setTurns((prev) => prev.filter((t) => t.id !== turnId))
      setPendingSince(Date.now())
      chatMutation.mutate({ session_id: sessionRef.current, query })
    },
    [pending, chatMutation],
  )

  useEffect(() => {
    const initial = q?.trim()
    if (!initial || handledQuery.current === initial) return
    handledQuery.current = initial
    sendQuery(initial)
    navigate({ search: {}, replace: true })
  }, [q, navigate, sendQuery])

  useEffect(() => {
    if (turns.length > 0 || pending) {
      scrollEndRef.current?.scrollIntoView({ behavior: "smooth" })
    }
  }, [turns.length, pending])

  const handleNewChat = () => {
    const next = crypto.randomUUID()
    sessionRef.current = next
    setSessionId(next)
    setTurns([])
    setDraft("")
    setPendingSince(null)
    requestAnimationFrame(() => composerRef.current?.focus())
  }

  const markFeedbackSaved = (
    messageId: string,
    rating: ChatFeedbackRating,
    comment: string,
  ) => {
    setTurns((prev) =>
      prev.map((t) =>
        t.id === messageId
          ? { ...t, feedback: { rating, comment, saved: true } }
          : t,
      ),
    )
  }

  const ctx = contextQuery.data
  const contextLine = formatContextLine(ctx)
  const suggestions = buildSuggestions(ctx)
  const firstUserTitle =
    turns.find((t) => t.role === "user")?.content ?? "Trợ lý AML"
  const lastScope = [...turns]
    .reverse()
    .map((t) => formatScopeSummary(t.response?.scope))
    .find(Boolean)

  if (turns.length === 0 && !pending) {
    return (
      <div className="mx-auto flex min-h-[calc(100svh-5rem)] w-full max-w-2xl flex-col justify-center gap-5 pb-[10vh]">
        <div className="flex flex-col gap-1.5">
          <h1 className="text-xl font-medium tracking-tight text-foreground">
            Trợ lý AML
          </h1>
          {contextLine && (
            <p className="text-sm text-muted-foreground tabular-nums">
              {contextLine}
            </p>
          )}
        </div>

        <CopilotComposer
          roomy
          autoFocus
          inputRef={composerRef}
          draft={draft}
          onChange={setDraft}
          onSend={() => sendQuery(draft)}
          busy={pending}
        />

        <div className="flex flex-wrap gap-2">
          {suggestions.map((s) => (
            <button
              key={s.query}
              type="button"
              onClick={() => sendQuery(s.query)}
              className="rounded-md border bg-background px-3 py-1.5 text-left text-xs text-foreground transition-colors hover:bg-muted"
            >
              {s.label}
            </button>
          ))}
        </div>

        <p className="text-xs text-muted-foreground">{AI_LABEL}</p>
      </div>
    )
  }

  return (
    <div className="flex min-h-[calc(100svh-4rem)] flex-col">
      <header className="sticky top-0 z-10 -mx-6 -mt-8 mb-6 flex h-12 shrink-0 items-center justify-between gap-4 border-b bg-background px-6">
        <div className="flex min-w-0 flex-1 items-baseline gap-3">
          <h1 className="min-w-0 truncate text-sm font-medium text-foreground">
            {firstUserTitle}
          </h1>
          {lastScope && (
            <span className="hidden shrink-0 text-xs tabular-nums text-muted-foreground lg:inline">
              {lastScope}
            </span>
          )}
        </div>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="shrink-0 gap-1.5 text-xs text-muted-foreground hover:text-foreground"
          onClick={handleNewChat}
        >
          <Plus aria-hidden="true" className="size-3.5" />
          Cuộc trò chuyện mới
        </Button>
      </header>

      <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col">
        <ol
          className="flex flex-1 flex-col gap-8 pb-6"
          aria-live="polite"
          aria-relevant="additions"
          aria-busy={pending}
        >
          {turns.map((turn, index) => {
            if (turn.role === "user") {
              return (
                <li
                  key={turn.id}
                  className="max-w-[85%] self-end rounded-md bg-muted px-4 py-2.5 text-sm leading-relaxed break-words [overflow-wrap:anywhere] whitespace-pre-wrap text-foreground sm:max-w-[80%]"
                >
                  {turn.content}
                </li>
              )
            }

            const res = turn.response
            const isLast = index === turns.length - 1 && !pending
            const prevUserQuery =
              index > 0 && turns[index - 1]?.role === "user"
                ? turns[index - 1].content
                : undefined

            if (res?.status === "error") {
              return (
                <li key={turn.id} className="flex flex-col gap-3">
                  {res.tools_called.length > 0 && (
                    <CopilotWorkLine tools={res.tools_called} />
                  )}
                  <div
                    role="alert"
                    className="flex flex-wrap items-center justify-between gap-4 rounded-md border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm"
                  >
                    <p className="text-foreground">{turn.content}</p>
                    {isLast && prevUserQuery && (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => retryLastTurn(turn.id, prevUserQuery)}
                      >
                        Thử lại
                      </Button>
                    )}
                  </div>
                </li>
              )
            }

            if (res?.status === "refused") {
              return (
                <li key={turn.id} className="flex flex-col gap-3">
                  <div className="flex flex-col gap-1.5 rounded-md border bg-muted/35 px-4 py-3">
                    <span className="text-xs font-medium text-muted-foreground">
                      Ngoài phạm vi hỗ trợ
                    </span>
                    <CopilotMarkdown content={turn.content} />
                  </div>

                  {res.followups && res.followups.length > 0 && (
                    <div className="flex flex-wrap gap-2">
                      {res.followups.map((fu) => (
                        <button
                          key={fu.query}
                          type="button"
                          onClick={() => sendQuery(fu.query)}
                          className="rounded-md border bg-background px-3 py-1.5 text-left text-xs text-foreground transition-colors hover:bg-muted"
                        >
                          {fu.label}
                        </button>
                      ))}
                    </div>
                  )}

                  <CopilotTurnActions
                    content={turn.content}
                    response={res}
                    feedback={turn.feedback}
                    onSaved={(r, c) => markFeedbackSaved(turn.id, r, c)}
                  />
                </li>
              )
            }

            return (
              <li key={turn.id} className="flex flex-col gap-3.5">
                {res && res.tools_called.length > 0 && (
                  <CopilotWorkLine tools={res.tools_called} />
                )}

                <CopilotMarkdown content={turn.content} />

                {res?.blocks?.map((block, bIdx) => (
                  <ChatBlockView
                    key={`${block.kind}-${bIdx}`}
                    block={block}
                    onAsk={sendQuery}
                  />
                ))}

                {res?.followups && res.followups.length > 0 && (
                  <div className="flex flex-wrap gap-2">
                    {res.followups.map((fu) => (
                      <button
                        key={fu.query}
                        type="button"
                        onClick={() => sendQuery(fu.query)}
                        className="rounded-md border bg-background px-3 py-1.5 text-left text-xs text-foreground transition-colors hover:bg-muted"
                      >
                        {fu.label}
                      </button>
                    ))}
                  </div>
                )}

                {res && (
                  <CopilotTurnActions
                    content={turn.content}
                    response={res}
                    feedback={turn.feedback}
                    onRetry={
                      isLast && prevUserQuery
                        ? () => retryLastTurn(turn.id, prevUserQuery)
                        : undefined
                    }
                    onSaved={(r, c) => markFeedbackSaved(turn.id, r, c)}
                  />
                )}
              </li>
            )
          })}
        </ol>

        {pending && (
          <div className="pb-6">
            <CopilotWorkLine pendingSince={pendingSince} />
          </div>
        )}

        <div ref={scrollEndRef} aria-hidden="true" />

        <div className="sticky bottom-0 z-10 mt-auto border-t bg-background pt-3 pb-2">
          <CopilotComposer
            autoFocus
            inputRef={composerRef}
            draft={draft}
            onChange={setDraft}
            onSend={() => sendQuery(draft)}
            busy={pending}
          />
          <p className="mt-1.5 text-center text-xs text-muted-foreground tabular-nums">
            {AI_LABEL}
            {draft.length > 1600
              ? ` · ${draft.length.toLocaleString("vi-VN")}/${MAX_QUERY_LENGTH.toLocaleString("vi-VN")}`
              : ""}
          </p>
        </div>
      </div>
    </div>
  )
}
