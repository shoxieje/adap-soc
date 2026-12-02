import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { isAxiosError } from "axios"
import { ArrowDown, ChevronRight, History, Plus } from "lucide-react"
import { useCallback, useEffect, useRef, useState } from "react"
import { z } from "zod"

import {
  getConversation,
  getCopilotContext,
  listConversations,
  sendChatMessage,
} from "@/api/ekyc"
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
import {
  CONVERSATIONS_KEY,
  CopilotHistory,
} from "@/components/Staff/CopilotHistory"
import { CopilotMarkdown } from "@/components/Staff/CopilotMarkdown"
import { CopilotTurnActions } from "@/components/Staff/CopilotTurnActions"
import { CopilotWorkLine } from "@/components/Staff/CopilotWorkLine"
import {
  buildSuggestions,
  type CopilotAction,
  copilotReducer,
  createInitialCopilotState,
  formatContextLine,
  formatCopilotFollowup,
  formatScopeSummary,
} from "@/components/Staff/copilotState"
import { AI_LABEL } from "@/components/Staff/labels"
import { Button } from "@/components/ui/button"
import { ScrollArea } from "@/components/ui/scroll-area"
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet"
import useAuth from "@/hooks/useAuth"
import { requireApp } from "@/lib/role"

export const Route = createFileRoute("/_layout/copilot")({
  component: CopilotPage,
  beforeLoad: requireApp("staff"),
  validateSearch: z.object({
    q: z.string().optional(),
    id: z.string().min(1).max(64).optional(),
  }),
  head: () => ({ meta: [{ title: "Trợ lý AML · Agentic KYC/AML" }] }),
})

/** Within this many pixels of the end, the reviewer is reading the latest turn. */
const NEAR_BOTTOM_PX = 120

function CopilotPage() {
  const { user } = useAuth()
  return user ? <CopilotWorkbench key={user.id} /> : null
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

/** The open conversation: a pure reducer, with the next state readable at once so a turn
 * can be sent from the action that started it. */
function useConversation(id: string | undefined) {
  const [state, setState] = useState(() =>
    createInitialCopilotState(id ?? crypto.randomUUID(), id !== undefined),
  )
  const current = useRef(state)
  const dispatch = useCallback((action: CopilotAction) => {
    const next = copilotReducer(current.current, action)
    if (next === current.current) return
    current.current = next
    setState(next)
    return next
  }, [])
  return [state, dispatch] as const
}

function CopilotWorkbench() {
  const { q, id } = Route.useSearch()
  const navigate = Route.useNavigate()
  const queryClient = useQueryClient()
  const [conversation, dispatch] = useConversation(id)
  const { sessionId, loading, turns, draft, pendingSince, announcement } =
    conversation
  const [historyOpen, setHistoryOpen] = useState(false)
  const [showJump, setShowJump] = useState(false)
  const handledQuery = useRef<string | null>(null)
  const viewportRef = useRef<HTMLElement | null>(null)
  const nearBottom = useRef(true)
  const composerRef = useRef<HTMLTextAreaElement | null>(null)

  // The URL names the conversation. A link, back or forward to another id opens it; no id
  // starts a new one. The id this page put in the URL after its own first turn opens nothing.
  const urlId = useRef(id)
  useEffect(() => {
    if (id === urlId.current) return
    urlId.current = id
    if (id === sessionId) return
    dispatch({
      type: "open_conversation",
      sessionId: id ?? crypto.randomUUID(),
      stored: id !== undefined,
    })
  }, [id, sessionId, dispatch])

  const stored = useQuery({
    queryKey: ["copilot-conversation", sessionId],
    queryFn: () => getConversation(sessionId),
    enabled: loading,
    gcTime: 0,
    retry: (count, error) =>
      !(isAxiosError(error) && error.response?.status === 404) && count < 2,
  })
  useEffect(() => {
    if (stored.data) {
      dispatch({ type: "load_conversation", conversation: stored.data })
    }
  }, [stored.data, dispatch])

  const listed = useQuery({
    queryKey: CONVERSATIONS_KEY,
    queryFn: listConversations,
  })

  const contextQuery = useQuery({
    queryKey: ["copilot-context"],
    queryFn: getCopilotContext,
  })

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
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: CONVERSATIONS_KEY }),
  })

  const pending = pendingSince !== null
  const { mutate: sendMessage } = chatMutation
  const startTurn = useCallback(
    (action: Extract<CopilotAction, { type: "send" | "retry_error" }>) => {
      const next = dispatch(action)
      const question = next?.turns[next.turns.length - 1]
      if (!next || question?.role !== "user") return false
      sendMessage({ session_id: next.sessionId, query: question.content })
      if (urlId.current !== next.sessionId) {
        urlId.current = next.sessionId
        navigate({ search: { id: next.sessionId }, replace: true })
      }
      return true
    },
    [dispatch, sendMessage, navigate],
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

  // `/copilot?q=…` (a link from another page) asks once, in a new conversation.
  useEffect(() => {
    const initial = q?.trim()
    if (!initial) {
      handledQuery.current = null
      return
    }
    if (pending || loading || handledQuery.current === initial) return
    if (!sendQuery(initial)) return
    handledQuery.current = initial
  }, [q, pending, loading, sendQuery])

  const scrollToEnd = useCallback((behavior: ScrollBehavior) => {
    const viewport = viewportRef.current
    viewport?.scrollTo({ top: viewport.scrollHeight, behavior })
  }, [])

  // Only the reviewer scrolling up leaves the end: a smooth scroll down, or content growing
  // under it, keeps following.
  const lastTop = useRef(0)
  const onScroll = useCallback(() => {
    const v = viewportRef.current
    if (!v) return
    const near = v.scrollHeight - v.scrollTop - v.clientHeight < NEAR_BOTTOM_PX
    if (near) nearBottom.current = true
    else if (v.scrollTop < lastTop.current) nearBottom.current = false
    lastTop.current = v.scrollTop
    setShowJump(!near)
  }, [])

  const attachViewport = useCallback(
    (root: HTMLDivElement | null) => {
      const viewport =
        root?.querySelector<HTMLElement>(
          '[data-slot="scroll-area-viewport"]',
        ) ?? null
      viewportRef.current = viewport
      if (!viewport) return
      viewport.addEventListener("scroll", onScroll, { passive: true })
      const grown = new ResizeObserver(() => {
        if (nearBottom.current) scrollToEnd("smooth")
      })
      if (viewport.firstElementChild) grown.observe(viewport.firstElementChild)
      return () => {
        viewport.removeEventListener("scroll", onScroll)
        grown.disconnect()
      }
    },
    [onScroll, scrollToEnd],
  )

  // A new turn or the pending line: follow it only if the reviewer was at the end.
  useEffect(() => {
    if (turns.length === 0 && !pending) return
    if (nearBottom.current) scrollToEnd("smooth")
  }, [turns.length, pending, scrollToEnd])

  // A conversation opened from the history starts at its last turn.
  useEffect(() => {
    if (loading) return
    nearBottom.current = true
    setShowJump(false)
    requestAnimationFrame(() => scrollToEnd("auto"))
  }, [loading, scrollToEnd])

  // Focus goes back to the composer when an answer arrives.
  const wasPending = useRef(pending)
  useEffect(() => {
    if (wasPending.current && !pending) composerRef.current?.focus()
    wasPending.current = pending
  }, [pending])

  const ctx = contextQuery.data
  const contextLine = formatContextLine(ctx)
  const suggestions = buildSuggestions(ctx)
  const firstUserTitle =
    listed.data?.conversations.find((c) => c.id === sessionId)?.title ??
    turns.find((t) => t.role === "user")?.content ??
    "Trợ lý AML"
  const lastScope = [...turns]
    .reverse()
    .map((t) => t.role === "assistant" && formatScopeSummary(t.response.scope))
    .find(Boolean)
  const empty = turns.length === 0 && !pending && !loading
  const notFound =
    loading &&
    isAxiosError(stored.error) &&
    stored.error.response?.status === 404

  const history = (
    <CopilotHistory activeId={id} onOpen={() => setHistoryOpen(false)} />
  )

  return (
    <div className="-mx-6 -my-8 flex h-svh min-h-0">
      <aside className="hidden w-60 shrink-0 flex-col border-r lg:flex">
        <div className="flex h-12 shrink-0 items-center border-b px-4 text-sm text-foreground">
          Lịch sử
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-2">{history}</div>
      </aside>

      <Sheet open={historyOpen} onOpenChange={setHistoryOpen}>
        <SheetContent side="left" className="w-72 gap-0 p-0">
          <SheetHeader className="h-12 justify-center border-b px-4 py-0">
            <SheetTitle className="text-sm font-normal">Lịch sử</SheetTitle>
            <SheetDescription className="sr-only">
              Các cuộc trò chuyện của bạn với Trợ lý AML
            </SheetDescription>
          </SheetHeader>
          <div className="min-h-0 flex-1 overflow-y-auto p-2">{history}</div>
        </SheetContent>
      </Sheet>

      <section className="flex min-w-0 flex-1 flex-col">
        <div className="sr-only" aria-live="polite" aria-atomic="true">
          {announcement && (
            <span key={announcement.id}>{announcement.text}</span>
          )}
        </div>
        <header className="flex h-12 shrink-0 items-center justify-between gap-3 border-b px-4 sm:px-6">
          <div className="flex min-w-0 flex-1 items-center gap-2">
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              className="-ml-2 shrink-0 text-muted-foreground lg:hidden"
              aria-label="Lịch sử"
              onClick={() => setHistoryOpen(true)}
            >
              <History aria-hidden="true" />
            </Button>
            <h1 className="min-w-0 truncate text-sm font-medium text-foreground">
              {empty ? "Trợ lý AML" : firstUserTitle}
            </h1>
            {lastScope && (
              <span className="hidden shrink-0 text-xs tabular-nums text-muted-foreground xl:inline">
                {lastScope}
              </span>
            )}
          </div>
          {(id !== undefined || !empty) && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="shrink-0 gap-1.5 text-xs text-muted-foreground hover:text-foreground"
              onClick={() => {
                navigate({ search: {} })
                requestAnimationFrame(() => composerRef.current?.focus())
              }}
            >
              <Plus aria-hidden="true" className="size-3.5" />
              <span className="hidden sm:inline">Cuộc trò chuyện mới</span>
              <span className="sr-only sm:hidden">Cuộc trò chuyện mới</span>
            </Button>
          )}
        </header>

        {empty ? (
          <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4 sm:px-6">
            <div className="mx-auto flex w-full max-w-2xl flex-1 flex-col justify-center gap-5 py-8 pb-[10vh]">
              {contextLine && (
                <p className="text-sm text-muted-foreground tabular-nums">
                  {contextLine}
                </p>
              )}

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
          </div>
        ) : (
          <>
            <div className="relative min-h-0 flex-1">
              <ScrollArea
                ref={attachViewport}
                className="h-full [&_[data-slot=scroll-area-viewport]>div]:block!"
              >
                <div className="mx-auto flex w-full max-w-3xl flex-col px-4 pt-6 sm:px-6">
                  {notFound ? (
                    <div className="flex flex-col items-start gap-3 py-10 text-sm">
                      <p className="text-foreground">
                        Không tìm thấy cuộc trò chuyện này.
                      </p>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => navigate({ search: {} })}
                      >
                        Cuộc trò chuyện mới
                      </Button>
                    </div>
                  ) : loading ? (
                    <p className="py-10 text-sm text-muted-foreground">
                      {stored.isError
                        ? "Chưa tải được cuộc trò chuyện. Vui lòng tải lại trang."
                        : "Đang tải cuộc trò chuyện…"}
                    </p>
                  ) : (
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
                                <p className="text-foreground">
                                  {turn.content}
                                </p>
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
                          citedRules: buildCitedRuleMap(
                            res.citations,
                            res.blocks,
                          ),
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
                              <CopilotWorkLine
                                tools={res.tools_called}
                                refs={refs}
                              />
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
                                {res.followups
                                  .map(formatCopilotFollowup)
                                  .map((fu) =>
                                    tokenizeRefs(fu.label, refs).some(
                                      (part) => part.kind !== "text",
                                    ) ? (
                                      <span
                                        key={fu.query}
                                        className="inline-flex items-center gap-1.5 rounded-md border bg-background px-3 py-1.5 text-xs text-foreground"
                                      >
                                        <span>
                                          <RefText
                                            text={fu.label}
                                            refs={refs}
                                          />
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
                  )}

                  {pending && (
                    <div className="pb-6">
                      <CopilotWorkLine pendingSince={pendingSince} />
                    </div>
                  )}
                </div>
              </ScrollArea>
              {showJump && (
                <Button
                  type="button"
                  variant="outline"
                  size="icon-sm"
                  aria-label="Xuống tin nhắn mới nhất"
                  className="absolute bottom-3 left-1/2 -translate-x-1/2 rounded-full bg-background shadow-sm"
                  onClick={() => scrollToEnd("smooth")}
                >
                  <ArrowDown aria-hidden="true" />
                </Button>
              )}
            </div>

            <div className="shrink-0 border-t bg-background px-4 pt-3 pb-2 sm:px-6">
              <div className="mx-auto w-full max-w-3xl">
                <CopilotComposer
                  autoFocus
                  inputRef={composerRef}
                  draft={draft}
                  onChange={setDraft}
                  onSend={() => sendQuery(draft)}
                  busy={pending || loading}
                />
                <p className="mt-1.5 text-center text-xs text-muted-foreground tabular-nums">
                  {AI_LABEL}
                  {draft.length > 1600
                    ? ` · ${draft.length.toLocaleString("vi-VN")}/${MAX_QUERY_LENGTH.toLocaleString("vi-VN")}`
                    : ""}
                </p>
              </div>
            </div>
          </>
        )}
      </section>
    </div>
  )
}
