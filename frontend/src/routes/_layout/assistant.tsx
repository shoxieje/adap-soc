import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { isAxiosError } from "axios"
import {
  Activity,
  ArrowDown,
  ArrowUpRight,
  BookOpen,
  History,
  PanelLeftClose,
  PanelLeftOpen,
  Scale,
  ShieldAlert,
  Sparkles,
  SquarePen,
  TrendingUp,
} from "lucide-react"
import { useCallback, useEffect, useRef, useState } from "react"
import { z } from "zod"

import {
  getAssistantContext,
  getConversation,
  listConversations,
  sendChatMessage,
} from "@/api/ekyc"
import type { ChatRequest } from "@/client"
import {
  buildCitedLegalMap,
  buildCitedRuleMap,
  tokenizeLegalRefs,
} from "@/components/References/references"
import { ChatBlockView } from "@/components/Staff/AssistantBlocks"
import {
  AssistantComposer,
  MAX_QUERY_LENGTH,
} from "@/components/Staff/AssistantComposer"
import {
  AssistantHistory,
  CONVERSATIONS_KEY,
} from "@/components/Staff/AssistantHistory"
import { AssistantMarkdown } from "@/components/Staff/AssistantMarkdown"
import { AssistantSources } from "@/components/Staff/AssistantSources"
import { AssistantTurnActions } from "@/components/Staff/AssistantTurnActions"
import { AssistantWorkLine } from "@/components/Staff/AssistantWorkLine"
import {
  type AssistantAction,
  assistantReducer,
  buildSuggestions,
  chatFailureText,
  createInitialAssistantState,
  formatContextLine,
  formatScopeSummary,
  retryOnConversationBusy,
  visibleFollowups,
} from "@/components/Staff/assistantState"
import { Button } from "@/components/ui/button"
import { ScrollArea } from "@/components/ui/scroll-area"
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet"
import { Skeleton } from "@/components/ui/skeleton"
import useAuth from "@/hooks/useAuth"
import { t, useI18n } from "@/lib/i18n"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/assistant")({
  component: AssistantPage,
  beforeLoad: requireApp("staff"),
  validateSearch: z.object({
    q: z.string().optional(),
    id: z.string().min(1).max(64).optional(),
  }),
  head: () => ({ meta: [{ title: `${t("nav.aml_assistant")} · Adap SOC` }] }),
})

/** Within this many pixels of the end, the reviewer is reading the latest turn. */
const NEAR_BOTTOM_PX = 120

function AssistantPage() {
  const { user } = useAuth()
  const lastUserId = useRef<string | null>(null)
  const [mountKey, setMountKey] = useState(0)
  useEffect(() => {
    if (!user) return
    if (lastUserId.current && lastUserId.current !== user.id) {
      setMountKey((k) => k + 1)
    }
    lastUserId.current = user.id
  }, [user])
  return <AssistantWorkbench key={mountKey} />
}

/** The open conversation: a pure reducer, with the next state readable at once so a turn
 * can be sent from the action that started it. */
function useConversation(id: string | undefined) {
  const [state, setState] = useState(() =>
    createInitialAssistantState(id ?? crypto.randomUUID(), id !== undefined),
  )
  const current = useRef(state)
  const dispatch = useCallback((action: AssistantAction) => {
    const next = assistantReducer(current.current, action)
    if (next === current.current) return
    current.current = next
    setState(next)
    return next
  }, [])
  return [state, dispatch] as const
}

function AssistantWorkbench() {
  const { tx, t, intlLocale: localeTag } = useI18n()
  const { q, id } = Route.useSearch()
  const navigate = Route.useNavigate()
  const queryClient = useQueryClient()
  const [conversation, dispatch] = useConversation(id)
  const { sessionId, loading, turns, draft, pendingSince, announcement } =
    conversation
  const [historyOpen, setHistoryOpen] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [showJump, setShowJump] = useState(false)
  const handledQuery = useRef<string | null>(null)
  const viewportRef = useRef<HTMLElement | null>(null)
  const nearBottom = useRef(true)
  // An opened conversation holds its last question in view while its answers render, until
  // the reviewer scrolls, clicks or types.
  const pinned = useRef(false)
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
    queryKey: ["assistant-conversation", sessionId],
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
    queryKey: ["assistant-context"],
    queryFn: getAssistantContext,
  })

  const chatMutation = useMutation({
    mutationFn: (body: ChatRequest) =>
      retryOnConversationBusy(() => sendChatMessage(body)),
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
        message: chatFailureText(error),
      }),
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: CONVERSATIONS_KEY }),
  })

  const pending = pendingSince !== null
  const { mutate: sendMessage } = chatMutation
  const startTurn = useCallback(
    (action: Extract<AssistantAction, { type: "send" | "retry_error" }>) => {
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
    (query: string) => {
      // Asking always shows the new turn, wherever the reviewer had scrolled.
      pinned.current = false
      nearBottom.current = true
      return startTurn({
        type: "send",
        query,
        userTurnId: `u-${crypto.randomUUID()}`,
        now: Date.now(),
      })
    },
    [startTurn],
  )

  const setDraft = (draft: string) => dispatch({ type: "set_draft", draft })

  // `/assistant?q=…` (a link from another page) asks once, in a new conversation.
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

  /** Scrolls the last question to the top; false when there is none. */
  const scrollToQuestion = useCallback(() => {
    const viewport = viewportRef.current
    const asked = viewport?.querySelectorAll("[data-question]")
    const last = asked?.[asked.length - 1]
    if (!viewport || !last) return false
    const top =
      last.getBoundingClientRect().top -
      viewport.getBoundingClientRect().top +
      viewport.scrollTop
    viewport.scrollTo({ top: Math.max(0, top - 16), behavior: "auto" })
    return true
  }, [])

  // Only the reviewer scrolling up leaves the end: a smooth scroll down, or content growing
  // under it, keeps following.
  const lastTop = useRef(0)
  const onScroll = useCallback(() => {
    const v = viewportRef.current
    if (!v) return
    const near = v.scrollHeight - v.scrollTop - v.clientHeight < NEAR_BOTTOM_PX
    if (pinned.current) nearBottom.current = false
    else if (near) nearBottom.current = true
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
      const unpin = () => {
        pinned.current = false
      }
      const reading = ["wheel", "touchstart", "pointerdown", "keydown"]
      for (const e of reading)
        viewport.addEventListener(e, unpin, { passive: true })
      const grown = new ResizeObserver(() => {
        if (pinned.current) scrollToQuestion()
        else if (nearBottom.current) scrollToEnd("smooth")
      })
      if (viewport.firstElementChild) grown.observe(viewport.firstElementChild)
      return () => {
        viewport.removeEventListener("scroll", onScroll)
        for (const e of reading) viewport.removeEventListener(e, unpin)
        grown.disconnect()
      }
    },
    [onScroll, scrollToEnd, scrollToQuestion],
  )

  // A new turn or the pending line: follow it only if the reviewer was at the end.
  useEffect(() => {
    if (turns.length === 0 && !pending) return
    if (nearBottom.current) scrollToEnd("smooth")
  }, [turns.length, pending, scrollToEnd])

  // A conversation opened from the history starts at its last question, so a long answer is
  // read from its first line.
  useEffect(() => {
    if (loading) return
    void sessionId
    requestAnimationFrame(() => {
      pinned.current = scrollToQuestion()
      nearBottom.current = !pinned.current
      if (!pinned.current) {
        setShowJump(false)
        scrollToEnd("auto")
      }
    })
  }, [loading, sessionId, scrollToEnd, scrollToQuestion])

  // Focus goes back to the composer when an answer arrives.
  const wasPending = useRef(pending)
  useEffect(() => {
    if (wasPending.current && !pending) composerRef.current?.focus()
    wasPending.current = pending
  }, [pending])

  const ctx = contextQuery.data
  const contextLine = formatContextLine(ctx)
  const suggestions = buildSuggestions(ctx)
  const listedTitle = listed.data?.conversations.find(
    (c) => c.id === sessionId,
  )?.title
  const firstUserTitle =
    listedTitle ??
    turns.find((t) => t.role === "user")?.content ??
    t("nav.aml_assistant")
  const titlePending =
    loading && !stored.isError && !listedTitle && turns.length === 0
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
    <AssistantHistory activeId={id} onOpen={() => setHistoryOpen(false)} />
  )
  const conversationCount = listed.data?.conversations.length ?? 0
  const startNew = () => {
    navigate({ search: {} })
    requestAnimationFrame(() => composerRef.current?.focus())
  }
  const starterIcon = (index: number) => {
    const icons = [Activity, TrendingUp, ShieldAlert, Scale]
    const Icon = icons[index % icons.length]
    return (
      <Icon
        aria-hidden="true"
        className="size-4 shrink-0 text-muted-foreground transition-colors group-hover:text-primary"
      />
    )
  }

  return (
    <div className="flex h-[calc(100svh-5.75rem)] min-h-[34rem] overflow-hidden rounded-xl border bg-card shadow-xs">
      {sidebarOpen && (
        <aside className="hidden w-64 shrink-0 flex-col border-r bg-muted/35 md:flex">
          <div className="flex h-12 shrink-0 items-center justify-between border-b border-border-subtle px-3.5">
            <div className="flex items-center gap-2">
              <span className="text-[13px] font-medium text-foreground">
                {tx("History", "Lịch sử")}
              </span>
              {conversationCount > 0 && (
                <span className="rounded-full bg-muted px-1.5 py-0.5 text-[11px] tabular-nums text-muted-foreground">
                  {conversationCount}
                </span>
              )}
            </div>
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              className="text-muted-foreground hover:text-foreground"
              aria-label={tx("Collapse history", "Thu gọn lịch sử")}
              title={tx("Collapse history", "Thu gọn lịch sử")}
              onClick={() => setSidebarOpen(false)}
            >
              <PanelLeftClose aria-hidden="true" className="size-4" />
            </Button>
          </div>
          <div className="p-2.5 pb-1">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="w-full justify-start gap-2 bg-card text-[13px] font-normal shadow-2xs"
              onClick={startNew}
            >
              <SquarePen
                aria-hidden="true"
                className="size-3.5 text-muted-foreground"
              />
              {tx("New conversation", "Cuộc trò chuyện mới")}
            </Button>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto px-2 py-2">
            {history}
          </div>
        </aside>
      )}

      <Sheet open={historyOpen} onOpenChange={setHistoryOpen}>
        <SheetContent side="left" className="w-72 gap-0 p-0">
          <SheetHeader className="h-12 justify-center border-b px-4 py-0">
            <SheetTitle className="text-sm font-medium">
              {tx("History", "Lịch sử")}
            </SheetTitle>
            <SheetDescription className="sr-only">
              {tx(
                "Your conversations with the AML Assistant",
                "Các cuộc trò chuyện của bạn với Trợ lý AML",
              )}
            </SheetDescription>
          </SheetHeader>
          <div className="p-2.5 pb-1">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="w-full justify-start gap-2 text-[13px] font-normal"
              onClick={() => {
                setHistoryOpen(false)
                startNew()
              }}
            >
              <SquarePen
                aria-hidden="true"
                className="size-3.5 text-muted-foreground"
              />
              {tx("New conversation", "Cuộc trò chuyện mới")}
            </Button>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto p-2">{history}</div>
        </SheetContent>
      </Sheet>

      <section className="flex min-w-0 flex-1 flex-col bg-card">
        <div className="sr-only" aria-live="polite" aria-atomic="true">
          {announcement && (
            <span key={announcement.id}>{announcement.text}</span>
          )}
        </div>
        <header className="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-border-subtle px-4">
          <div className="flex min-w-0 flex-1 items-center gap-2">
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              className="-ml-1.5 shrink-0 text-muted-foreground md:hidden"
              aria-label={tx("History", "Lịch sử")}
              onClick={() => setHistoryOpen(true)}
            >
              <History aria-hidden="true" className="size-4" />
            </Button>
            {!sidebarOpen && (
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                className="-ml-1.5 hidden shrink-0 text-muted-foreground hover:text-foreground md:inline-flex"
                aria-label={tx("Open history", "Mở lịch sử")}
                title={tx("Open history", "Mở lịch sử")}
                onClick={() => setSidebarOpen(true)}
              >
                <PanelLeftOpen aria-hidden="true" className="size-4" />
              </Button>
            )}
            {empty ? (
              <span className="truncate text-[13px] font-medium text-muted-foreground">
                {tx("New conversation", "Cuộc trò chuyện mới")}
              </span>
            ) : titlePending ? (
              <Skeleton className="h-4 w-48" />
            ) : (
              <h1 className="min-w-0 truncate text-sm font-medium text-foreground">
                {firstUserTitle}
              </h1>
            )}
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {lastScope && (
              <span className="hidden rounded-full bg-muted px-2.5 py-0.5 text-[11px] tabular-nums text-muted-foreground lg:inline-flex">
                {lastScope}
              </span>
            )}
            {(!empty || !sidebarOpen) && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="gap-1.5 text-xs text-muted-foreground hover:text-foreground"
                onClick={startNew}
              >
                <SquarePen aria-hidden="true" className="size-3.5" />
                <span className="hidden sm:inline">{tx("New", "Mới")}</span>
              </Button>
            )}
          </div>
        </header>

        {empty ? (
          <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4 sm:px-8">
            <div className="mx-auto flex w-full max-w-2xl flex-1 flex-col justify-center gap-6 py-8">
              <div className="flex flex-col gap-2.5">
                <div className="flex items-center gap-3">
                  <span
                    aria-hidden="true"
                    className="flex size-9 items-center justify-center rounded-lg border border-primary/20 bg-crimson-50 text-primary"
                  >
                    <Sparkles className="size-4" />
                  </span>
                  <div className="flex flex-col">
                    <h1 className="text-xl font-semibold tracking-tight text-foreground">
                      {t("nav.aml_assistant")}
                    </h1>
                    {contextLine ? (
                      <p className="text-[13px] text-muted-foreground tabular-nums">
                        {contextLine}
                      </p>
                    ) : contextQuery.isPending ? (
                      <Skeleton className="mt-1 h-4 w-72" />
                    ) : null}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-border-subtle bg-muted/50 px-2.5 py-0.5 text-[11px] text-muted-foreground">
                    <Activity aria-hidden="true" className="size-3" />
                    {tx("Alerts & network groups", "Cảnh báo & cụm mạng lưới")}
                  </span>
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-border-subtle bg-muted/50 px-2.5 py-0.5 text-[11px] text-muted-foreground">
                    <ShieldAlert aria-hidden="true" className="size-3" />
                    {tx("33 AML rules", "33 quy chuẩn AML")}
                  </span>
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-border-subtle bg-muted/50 px-2.5 py-0.5 text-[11px] text-muted-foreground">
                    <BookOpen aria-hidden="true" className="size-3" />
                    {tx("AML regulations", "Văn bản pháp lý PCRT")}
                  </span>
                </div>
              </div>

              <AssistantComposer
                roomy
                autoFocus
                inputRef={composerRef}
                draft={draft}
                onChange={setDraft}
                onSend={() => sendQuery(draft)}
                busy={pending}
              />

              <div className="flex flex-col gap-2">
                <span className="text-xs font-medium text-muted-foreground">
                  {tx("Quick lookups", "Gợi ý tra cứu nhanh")}
                </span>
                <ul className="grid gap-2 sm:grid-cols-2">
                  {suggestions.map((s, idx) => (
                    <li key={s.query}>
                      <button
                        type="button"
                        onClick={() => sendQuery(s.query)}
                        className="group flex h-full w-full items-center gap-3 rounded-xl border border-border bg-muted/25 px-3.5 py-3 text-left text-[13px] text-foreground transition-all hover:border-foreground/20 hover:bg-muted/60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                      >
                        {starterIcon(idx)}
                        <span className="min-w-0 flex-1 leading-snug">
                          {s.label}
                        </span>
                        <ArrowUpRight
                          aria-hidden="true"
                          className="size-3.5 shrink-0 text-muted-foreground/70 transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-foreground"
                        />
                      </button>
                    </li>
                  ))}
                </ul>
              </div>

              <p className="text-xs text-muted-foreground">
                {tx(
                  "The assistant only summarizes metrics and cites sources; all review decisions are made by staff.",
                  "Trợ lý chỉ tổng hợp số liệu và trích dẫn nguồn; mọi quyết định thẩm định do nhân viên thực hiện.",
                )}
              </p>
            </div>
          </div>
        ) : (
          <>
            <div className="relative min-h-0 flex-1">
              <ScrollArea
                ref={attachViewport}
                className="h-full [&_[data-slot=scroll-area-viewport]>div]:block!"
              >
                <div className="mx-auto flex w-full max-w-4xl flex-col px-4 pt-6 sm:px-6">
                  {notFound ? (
                    <div className="flex flex-col items-start gap-3 py-10 text-sm">
                      <p className="text-foreground">
                        {tx(
                          "This conversation could not be found.",
                          "Không tìm thấy cuộc trò chuyện này.",
                        )}
                      </p>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => navigate({ search: {} })}
                      >
                        {tx("New conversation", "Cuộc trò chuyện mới")}
                      </Button>
                    </div>
                  ) : loading ? (
                    stored.isError ? (
                      <p className="py-10 text-sm text-muted-foreground">
                        <span>
                          {tx(
                            "Could not load conversation.",
                            "Chưa tải được cuộc trò chuyện.",
                          )}{" "}
                        </span>
                        <button
                          type="button"
                          onClick={() => stored.refetch()}
                          className="text-primary underline underline-offset-4 hover:text-primary-hover"
                        >
                          {t("common.retry")}
                        </button>
                      </p>
                    ) : (
                      <ol className="flex flex-1 flex-col gap-8 pb-6">
                        <li className="w-72 max-w-[80%] self-end rounded-xl bg-secondary px-4 py-3">
                          <Skeleton className="h-4 w-full" />
                        </li>
                        <li className="flex flex-col gap-2.5">
                          <Skeleton className="h-3.5 w-36" />
                          <Skeleton className="h-4 w-full" />
                          <Skeleton className="h-4 w-11/12" />
                          <Skeleton className="h-4 w-3/4" />
                        </li>
                        <li className="w-56 max-w-[80%] self-end rounded-xl bg-secondary px-4 py-3">
                          <Skeleton className="h-4 w-full" />
                        </li>
                        <li className="flex flex-col gap-2.5">
                          <Skeleton className="h-3.5 w-28" />
                          <Skeleton className="h-4 w-5/6" />
                          <Skeleton className="h-4 w-2/3" />
                        </li>
                      </ol>
                    )
                  ) : (
                    <ol className="flex flex-1 flex-col gap-8 pb-20">
                      {turns.map((turn, index) => {
                        if (turn.role === "user") {
                          return (
                            <li
                              key={turn.id}
                              data-question
                              className={cn(
                                "max-w-[85%] self-end rounded-2xl rounded-br-sm border border-border-subtle bg-muted/70 px-4 py-2.5 text-sm leading-relaxed break-words [overflow-wrap:anywhere] whitespace-pre-wrap text-foreground sm:max-w-[75%]",
                                index > 0 && "mt-2",
                              )}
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
                                <AssistantWorkLine tools={res.tools_called} />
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
                                    {t("common.retry")}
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
                          <AssistantMarkdown
                            content={turn.content}
                            refs={refs}
                            className="gap-3 text-[15px] leading-7"
                          />
                        )

                        return (
                          <li key={turn.id} className="flex flex-col gap-4">
                            {res.tools_called.length > 0 && (
                              <AssistantWorkLine
                                tools={res.tools_called}
                                refs={refs}
                              />
                            )}

                            {res.status === "refused" ? (
                              <div className="flex flex-col gap-1.5 rounded-lg border bg-muted/40 px-4 py-3">
                                <span className="text-xs font-medium text-muted-foreground">
                                  {tx(
                                    "Outside supported scope",
                                    "Ngoài phạm vi hỗ trợ",
                                  )}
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

                            <AssistantSources citations={res.citations} />

                            {visibleFollowups(res).length > 0 && (
                              <div className="flex flex-wrap gap-2">
                                {visibleFollowups(res).map((fu) => (
                                  <button
                                    key={fu.query}
                                    type="button"
                                    onClick={() => sendQuery(fu.query)}
                                    className="rounded-full border bg-card px-3 py-1.5 text-left text-xs text-foreground transition-colors hover:border-foreground/20 hover:bg-accent/60"
                                  >
                                    {fu.label}
                                  </button>
                                ))}
                              </div>
                            )}

                            <AssistantTurnActions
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
                      <AssistantWorkLine pendingSince={pendingSince} />
                    </div>
                  )}
                </div>
              </ScrollArea>
              {showJump && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  aria-label={tx(
                    "Jump to latest message",
                    "Xuống tin nhắn mới nhất",
                  )}
                  className="absolute bottom-4 left-1/2 z-10 h-8 -translate-x-1/2 gap-1.5 rounded-full bg-card/95 px-3 text-xs shadow-sm backdrop-blur-xs"
                  onClick={() => {
                    pinned.current = false
                    scrollToEnd("smooth")
                  }}
                >
                  <ArrowDown aria-hidden="true" className="size-3.5" />
                  {tx("Latest", "Mới nhất")}
                </Button>
              )}
            </div>

            <div className="shrink-0 border-t border-border-subtle bg-card px-4 py-3 sm:px-6">
              <div className="mx-auto w-full max-w-4xl">
                <AssistantComposer
                  autoFocus
                  inputRef={composerRef}
                  draft={draft}
                  onChange={setDraft}
                  onSend={() => sendQuery(draft)}
                  busy={pending || loading}
                />
                {draft.length > 1600 && (
                  <p className="mt-1.5 text-center text-xs text-muted-foreground tabular-nums">
                    {draft.length.toLocaleString(localeTag)}/
                    {MAX_QUERY_LENGTH.toLocaleString(localeTag)}
                  </p>
                )}
              </div>
            </div>
          </>
        )}
      </section>
    </div>
  )
}
