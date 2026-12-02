import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { isAxiosError } from "axios"
import { ChevronRight, Plus } from "lucide-react"
import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { z } from "zod"

import { getCopilotContext, sendChatMessage } from "@/api/ekyc"
import { RefText } from "@/components/References/RefText"
import {
  buildCitedLegalMap,
  buildCitedRuleMap,
  tokenizeLegalRefs,
  tokenizeRefs,
} from "@/components/References/references"
import { ChatBlockView } from "@/components/Staff/CopilotBlocks"
import {
  CopilotComposer,
  MAX_QUERY_LENGTH,
} from "@/components/Staff/CopilotComposer"
import { CopilotMarkdown } from "@/components/Staff/CopilotMarkdown"
import { CopilotTurnActions } from "@/components/Staff/CopilotTurnActions"
import { CopilotWorkLine } from "@/components/Staff/CopilotWorkLine"
import {
  buildSuggestions,
  type CopilotAction,
  type CopilotConversationState,
  copilotReducer,
  createInitialCopilotState,
  formatContextLine,
  formatCopilotFollowup,
  formatScopeSummary,
} from "@/components/Staff/copilotState"
import { AI_LABEL } from "@/components/Staff/labels"
import { Button } from "@/components/ui/button"
import useAuth from "@/hooks/useAuth"
import { requireApp } from "@/lib/role"

export const Route = createFileRoute("/_layout/copilot")({
  component: CopilotPage,
  beforeLoad: requireApp("staff"),
  validateSearch: z.object({ q: z.string().optional() }),
  head: () => ({ meta: [{ title: "Trợ lý AML · Agentic KYC/AML" }] }),
})

function CopilotPage() {
  const { user } = useAuth()
  return user ? <CopilotWorkbench key={user.id} reviewerId={user.id} /> : null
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

function newConversation(): CopilotConversationState {
  return createInitialCopilotState(crypto.randomUUID())
}

function CopilotWorkbench({ reviewerId }: { reviewerId: string }) {
  const { q } = Route.useSearch()
  const navigate = Route.useNavigate()
  const queryClient = useQueryClient()
  const conversationKey = useMemo(
    () => ["copilot-conversation", reviewerId],
    [reviewerId],
  )
  // Keep the active session across route changes. Signing out clears the query cache.
  const { data: conversation } = useQuery({
    queryKey: conversationKey,
    queryFn: ({ client, queryKey }) =>
      client.getQueryData<CopilotConversationState>(queryKey) ??
      newConversation(),
    enabled: false,
    initialData: newConversation,
    gcTime: Infinity,
  })
  const { sessionId, turns, draft, pendingSince, announcement } = conversation
  const [restoredAnnouncementId] = useState(announcement?.id)
  const handledQuery = useRef<string | null>(null)
  const scrollEndRef = useRef<HTMLDivElement | null>(null)
  const composerRef = useRef<HTMLTextAreaElement | null>(null)

  const contextQuery = useQuery({
    queryKey: ["copilot-context"],
    queryFn: getCopilotContext,
  })

  const dispatch = useCallback(
    (action: CopilotAction) => {
      const current =
        queryClient.getQueryData<CopilotConversationState>(conversationKey)
      // A request can settle after navigation or sign-out.
      if (!current) return
      const next = copilotReducer(current, action)
      if (next === current) return
      queryClient.setQueryData(conversationKey, next)
      return next
    },
    [queryClient, conversationKey],
  )

  const chatMutation = useMutation({
    mutationFn: sendChatMessage,
    onSuccess: (response, sent) =>
      dispatch({
        type: "receive_answer",
        sessionId: sent.session_id,
        response,
      }),
    onError: (error, sent) =>
      dispatch({
        type: "receive_error",
        sessionId: sent.session_id,
        errorId: `err-${crypto.randomUUID()}`,
        message: failureText(error),
      }),
  })

  const pending = pendingSince !== null
  const { mutate: sendMessage } = chatMutation
  const startTurn = useCallback(
    (action: Extract<CopilotAction, { type: "send" | "retry_error" }>) => {
      const next = dispatch(action)
      const question = next?.turns[next.turns.length - 1]
      if (!next || question?.role !== "user") return false
      sendMessage({ session_id: next.sessionId, query: question.content })
      return true
    },
    [dispatch, sendMessage],
  )

  const sendQuery = useCallback(
    (query: string) =>
      startTurn({
        type: "send",
        query,
        userTurnId: `u-${crypto.randomUUID()}`,
        now: Date.now(),
      }),
    [startTurn],
  )

  const setDraft = (draft: string) => dispatch({ type: "set_draft", draft })

  useEffect(() => {
    const initial = q?.trim()
    if (!initial) {
      handledQuery.current = null
      return
    }
    if (pending || handledQuery.current === initial || !sendQuery(initial))
      return
    handledQuery.current = initial
    navigate({ search: {}, replace: true })
  }, [q, navigate, pending, sendQuery])

  useEffect(() => {
    if (turns.length > 0 || pending) {
      scrollEndRef.current?.scrollIntoView({ behavior: "smooth" })
    }
  }, [turns.length, pending])

  const handleNewChat = () => {
    dispatch({ type: "new_conversation", nextSessionId: crypto.randomUUID() })
    requestAnimationFrame(() => composerRef.current?.focus())
  }

  const ctx = contextQuery.data
  const contextLine = formatContextLine(ctx)
  const suggestions = buildSuggestions(ctx)
  const firstUserTitle =
    turns.find((t) => t.role === "user")?.content ?? "Trợ lý AML"
  const lastScope = [...turns]
    .reverse()
    .map((t) => t.role === "assistant" && formatScopeSummary(t.response.scope))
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
      <div className="sr-only" aria-live="polite" aria-atomic="true">
        {announcement && announcement.id !== restoredAnnouncementId && (
          <span key={announcement.id}>{announcement.text}</span>
        )}
      </div>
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
        <ol className="flex flex-1 flex-col gap-8 pb-6">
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
            if (res.status === "error") {
              return (
                <li key={turn.id} className="flex flex-col gap-3">
                  {res.tools_called.length > 0 && (
                    <CopilotWorkLine tools={res.tools_called} />
                  )}
                  <div className="flex flex-wrap items-center justify-between gap-4 rounded-md border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm">
                    <p className="text-foreground">{turn.content}</p>
                    {index === turns.length - 1 && !pending && (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() =>
                          startTurn({
                            type: "retry_error",
                            errorTurnId: turn.id,
                            now: Date.now(),
                          })
                        }
                      >
                        Thử lại
                      </Button>
                    )}
                  </div>
                </li>
              )
            }

            const refs = {
              citedRules: buildCitedRuleMap(res.citations, res.blocks),
              citedLegal: buildCitedLegalMap(res.citations),
            }
            const question = turns[index - 1]?.content ?? ""
            const highlights = new Set(
              tokenizeLegalRefs(
                `${question}\n${turn.content}`,
                refs.citedLegal,
              ).flatMap((part) =>
                part.kind === "legalRef" ? [part.legal.ref] : [],
              ),
            )
            const answer = (
              <CopilotMarkdown content={turn.content} refs={refs} />
            )

            return (
              <li key={turn.id} className="flex flex-col gap-3.5">
                {res.tools_called.length > 0 && (
                  <CopilotWorkLine tools={res.tools_called} refs={refs} />
                )}

                {res.status === "refused" ? (
                  <div className="flex flex-col gap-1.5 rounded-md border bg-muted/35 px-4 py-3">
                    <span className="text-xs font-medium text-muted-foreground">
                      Ngoài phạm vi hỗ trợ
                    </span>
                    {answer}
                  </div>
                ) : (
                  answer
                )}

                {res.blocks?.map((block, bIdx) => (
                  <ChatBlockView
                    key={`${block.kind}-${bIdx}`}
                    block={block}
                    refs={refs}
                    onAsk={sendQuery}
                    highlights={highlights}
                  />
                ))}

                {res.followups && res.followups.length > 0 && (
                  <div className="flex flex-wrap gap-2">
                    {res.followups.map(formatCopilotFollowup).map((fu) =>
                      tokenizeRefs(fu.label, refs).some(
                        (part) => part.kind !== "text",
                      ) ? (
                        <span
                          key={fu.query}
                          className="inline-flex items-center gap-1.5 rounded-md border bg-background px-3 py-1.5 text-xs text-foreground"
                        >
                          <span>
                            <RefText text={fu.label} refs={refs} />
                          </span>
                          <button
                            type="button"
                            aria-label={`Hỏi Trợ lý: ${fu.label}`}
                            onClick={() => sendQuery(fu.query)}
                            className="rounded-sm hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring"
                          >
                            <ChevronRight
                              aria-hidden="true"
                              className="size-4"
                            />
                          </button>
                        </span>
                      ) : (
                        <button
                          key={fu.query}
                          type="button"
                          onClick={() => sendQuery(fu.query)}
                          className="rounded-md border bg-background px-3 py-1.5 text-left text-xs text-foreground transition-colors hover:bg-muted"
                        >
                          {fu.label}
                        </button>
                      ),
                    )}
                  </div>
                )}

                <CopilotTurnActions
                  content={turn.content}
                  response={res}
                  feedback={turn.feedback}
                  onSaved={(rating, comment) =>
                    dispatch({
                      type: "save_feedback",
                      sessionId,
                      messageId: turn.id,
                      rating,
                      comment,
                    })
                  }
                />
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
