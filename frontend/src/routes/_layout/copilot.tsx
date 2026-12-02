import { useMutation, useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { isAxiosError } from "axios"
import {
  ArrowUp,
  Check,
  Copy,
  Plus,
  RotateCw,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react"
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react"
import { toast } from "sonner"
import { z } from "zod"

import {
  getCopilotContext,
  sendChatFeedback,
  sendChatMessage,
} from "@/api/ekyc"
import type { ChatFeedbackRequest, ChatResponse } from "@/client"
import { ChatBlockView, SafeMarkdown } from "@/components/Staff/CopilotBlocks"
import { CopilotSources } from "@/components/Staff/CopilotSources"
import { CopilotWorkLine } from "@/components/Staff/CopilotWorkLine"
import { formatScopeSummary } from "@/components/Staff/copilotState"
import { AI_LABEL } from "@/components/Staff/labels"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { requireApp } from "@/lib/role"

export const Route = createFileRoute("/_layout/copilot")({
  component: CopilotWorkbench,
  beforeLoad: requireApp("staff"),
  validateSearch: z.object({ q: z.string().optional() }),
  head: () => ({ meta: [{ title: "Trợ lý AML · Agentic KYC/AML" }] }),
})

type ChatFeedbackRating = ChatFeedbackRequest["rating"]

interface ChatTurn {
  id: string
  role: "user" | "assistant"
  content: string
  response?: ChatResponse
  feedback?: {
    rating: ChatFeedbackRating
    comment: string
    saved: boolean
  }
}

const SUGGESTIONS: readonly { label: string; query: string }[] = [
  {
    label: "Tóm tắt cảnh báo ngày gần nhất",
    query: "Tóm tắt cảnh báo rửa tiền và cơ cấu kênh ngày gần nhất",
  },
  {
    label: "Xu hướng và quy chuẩn nổi bật",
    query:
      "So sánh xu hướng cảnh báo các ngày gần nhất, rồi giải thích luật tốc độ xuất hiện nhiều nhất",
  },
  {
    label: "Độ trôi mô hình và mạng lưới",
    query: "Kiểm tra độ trôi mô hình (PSI > 0.2) và các cụm mạng lưới đang mở",
  },
  {
    label: "Điều 28 Luật PCRT quy định gì?",
    query: "Điều 28 Luật PCRT quy định gì?",
  },
]

const formatDay = (iso: string) =>
  `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`

function failureText(error: unknown): string {
  const status = isAxiosError(error) ? error.response?.status : undefined
  if (status === 401 || status === 403) {
    return "Phiên đăng nhập đã hết hạn hoặc bạn không có quyền dùng Trợ lý AML."
  }
  if (status === 409) {
    return "Một câu hỏi khác trong cuộc trò chuyện này vừa được trả lời. Vui lòng thử lại."
  }
  if (status === 422) {
    return "Tin nhắn quá dài (tối đa 2.000 ký tự). Vui lòng rút ngắn rồi gửi lại."
  }
  return "Chưa trả lời được yêu cầu này. Vui lòng thử lại."
}

function TurnActions({
  turn,
  response,
  onRetry,
  onSaved,
}: {
  turn: ChatTurn
  response: ChatResponse
  onRetry?: () => void
  onSaved: (rating: ChatFeedbackRating, comment: string) => void
}) {
  const [copied, setCopied] = useState(false)
  const [showNote, setShowNote] = useState(false)
  const [comment, setComment] = useState(turn.feedback?.comment ?? "")
  const [rating, setRating] = useState<ChatFeedbackRating | null>(
    turn.feedback?.rating ?? null,
  )

  const feedbackMutation = useMutation({
    mutationFn: sendChatFeedback,
    onSuccess: (res, vars) => {
      if (res.saved) {
        onSaved(vars.rating, vars.comment ?? "")
        setShowNote(false)
        toast.success("Đã ghi nhận đánh giá.")
      }
    },
    onError: () => {
      toast.error("Chưa lưu được đánh giá. Vui lòng thử lại.")
    },
  })

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(turn.content)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      toast.error("Không thể sao chép nội dung.")
    }
  }

  const rate = (next: ChatFeedbackRating) => {
    setRating(next)
    feedbackMutation.mutate({
      message_id: response.message_id,
      rating: next,
      comment: comment.trim() || null,
    })
  }

  const submitNote = () => {
    if (!rating) return
    feedbackMutation.mutate({
      message_id: response.message_id,
      rating,
      comment: comment.trim() || null,
    })
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="-ml-1.5 flex flex-wrap items-center gap-0.5 text-muted-foreground">
        <Button
          type="button"
          size="icon"
          variant="ghost"
          className="size-7 hover:text-foreground"
          aria-label={copied ? "Đã sao chép" : "Sao chép"}
          title={copied ? "Đã sao chép" : "Sao chép"}
          onClick={handleCopy}
        >
          {copied ? (
            <Check className="size-3.5" />
          ) : (
            <Copy className="size-3.5" />
          )}
        </Button>

        {onRetry && (
          <Button
            type="button"
            size="icon"
            variant="ghost"
            className="size-7 hover:text-foreground"
            aria-label="Thử lại"
            title="Thử lại"
            onClick={onRetry}
          >
            <RotateCw className="size-3.5" />
          </Button>
        )}

        <Button
          type="button"
          size="icon"
          variant={rating === "up" ? "secondary" : "ghost"}
          className="size-7 hover:text-foreground"
          aria-label="Hữu ích"
          title="Hữu ích"
          disabled={feedbackMutation.isPending}
          onClick={() => rate("up")}
        >
          <ThumbsUp className="size-3.5" />
        </Button>

        <Button
          type="button"
          size="icon"
          variant={rating === "down" ? "secondary" : "ghost"}
          className="size-7 hover:text-foreground"
          aria-label="Chưa chính xác"
          title="Chưa chính xác"
          disabled={feedbackMutation.isPending}
          onClick={() => rate("down")}
        >
          <ThumbsDown className="size-3.5" />
        </Button>

        <CopilotSources citations={response.citations} />

        {turn.feedback?.saved && (
          <button
            type="button"
            onClick={() => setShowNote((v) => !v)}
            className="ml-1.5 text-xs underline underline-offset-4 hover:text-foreground"
          >
            {turn.feedback.comment ? "Sửa ghi chú" : "Thêm ghi chú"}
          </button>
        )}
      </div>

      {showNote && rating && (
        <div className="flex flex-col gap-2 rounded-md border bg-card p-3">
          <Textarea
            rows={2}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Ghi chú thêm cho đánh giá này..."
            className="min-h-[52px] resize-none bg-background text-xs"
            maxLength={1000}
          />
          <div className="flex justify-end gap-1.5">
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="h-7 text-xs"
              onClick={() => setShowNote(false)}
            >
              Đóng
            </Button>
            <Button
              type="button"
              size="sm"
              className="h-7 text-xs"
              disabled={feedbackMutation.isPending}
              onClick={submitNote}
            >
              Lưu
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}

function Composer({
  draft,
  onChange,
  onSend,
  busy,
  roomy = false,
  autoFocus = false,
  inputRef,
}: {
  draft: string
  onChange: (value: string) => void
  onSend: () => void
  busy: boolean
  roomy?: boolean
  autoFocus?: boolean
  inputRef?: React.Ref<HTMLTextAreaElement>
}) {
  const ready = draft.trim().length > 0 && !busy
  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    if (ready) onSend()
  }

  return (
    <form onSubmit={handleSubmit} className="w-full">
      <div className="rounded-md border bg-card p-2 pl-3.5">
        <div className={roomy ? "flex flex-col gap-2" : "flex items-end gap-2"}>
          <Textarea
            ref={inputRef}
            autoFocus={autoFocus}
            rows={roomy ? 2 : 1}
            value={draft}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault()
                if (ready) onSend()
              }
            }}
            placeholder="Hỏi về cảnh báo AML, xu hướng, quy chuẩn hoặc pháp lý PCRT..."
            className={
              roomy
                ? "max-h-48 min-h-[60px] w-full resize-none border-0 bg-transparent p-0 pt-1 text-[15px] shadow-none focus-visible:ring-0"
                : "max-h-48 min-h-[36px] flex-1 resize-none border-0 bg-transparent p-0 py-1.5 text-[15px] shadow-none focus-visible:ring-0"
            }
            maxLength={2000}
            disabled={busy}
          />
          <div className={roomy ? "flex justify-end" : "shrink-0"}>
            <Button
              type="submit"
              size="icon"
              className="size-8"
              disabled={!ready}
              aria-label="Gửi"
            >
              <ArrowUp className="size-4" />
            </Button>
          </div>
        </div>
      </div>
    </form>
  )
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
    composerRef.current?.focus()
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
  const firstUserTitle =
    turns.find((t) => t.role === "user")?.content ?? "Cuộc trò chuyện mới"
  const lastScope = [...turns]
    .reverse()
    .map((t) => formatScopeSummary(t.response?.scope))
    .find(Boolean)

  if (turns.length === 0 && !pending) {
    return (
      <div className="mx-auto flex min-h-[calc(100svh-5rem)] w-full max-w-3xl flex-col items-center justify-center gap-5 pb-[10vh]">
        <h1 className="text-2xl font-medium tracking-tight text-foreground">
          Cần kiểm tra gì hôm nay?
        </h1>

        <Composer
          roomy
          autoFocus
          inputRef={composerRef}
          draft={draft}
          onChange={setDraft}
          onSend={() => sendQuery(draft)}
          busy={pending}
        />

        <div className="flex flex-wrap justify-center gap-2">
          {SUGGESTIONS.map((s) => (
            <button
              key={s.query}
              type="button"
              onClick={() => sendQuery(s.query)}
              className="rounded-md border bg-background px-3 py-1.5 text-xs text-foreground transition-colors hover:bg-muted"
            >
              {s.label}
            </button>
          ))}
        </div>

        {ctx && (
          <p className="text-center text-xs text-muted-foreground tabular-nums">
            {ctx.has_data && ctx.file_start && ctx.file_end
              ? `Dữ liệu replay: ${formatDay(ctx.file_start)} – ${formatDay(ctx.file_end)} · ${ctx.rule_count} quy chuẩn AML`
              : `${ctx.rule_count} quy chuẩn AML · ${ctx.legal_doc_count} văn bản pháp lý PCRT`}
          </p>
        )}
      </div>
    )
  }

  return (
    <div className="flex min-h-[calc(100svh-4rem)] flex-col">
      <header className="sticky top-0 z-10 -mx-6 -mt-8 mb-6 flex h-12 shrink-0 items-center justify-between gap-4 border-b bg-background px-6">
        <div className="flex min-w-0 items-baseline gap-3">
          <h1 className="truncate text-sm font-medium text-foreground">
            {firstUserTitle}
          </h1>
          {lastScope && (
            <span className="hidden shrink-0 text-xs tabular-nums text-muted-foreground md:inline">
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
          <Plus className="size-3.5" />
          Cuộc trò chuyện mới
        </Button>
      </header>

      <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col">
        <ol
          className="flex flex-1 flex-col gap-8 pb-8"
          aria-live="polite"
          aria-busy={pending}
        >
          {turns.map((turn, index) => {
            if (turn.role === "user") {
              return (
                <li
                  key={turn.id}
                  className="max-w-[80%] self-end rounded-md bg-muted px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap text-foreground"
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
                  <div className="flex items-center justify-between gap-4 rounded-md border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm">
                    <p className="text-foreground">{turn.content}</p>
                    {isLast && prevUserQuery && (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => sendQuery(prevUserQuery)}
                      >
                        Thử lại
                      </Button>
                    )}
                  </div>
                </li>
              )
            }

            return (
              <li key={turn.id} className="flex flex-col gap-3.5">
                {res && res.tools_called.length > 0 && (
                  <CopilotWorkLine tools={res.tools_called} />
                )}

                <SafeMarkdown content={turn.content} />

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
                        className="rounded-md border bg-background px-3 py-1.5 text-xs text-foreground transition-colors hover:bg-muted"
                      >
                        {fu.label}
                      </button>
                    ))}
                  </div>
                )}

                {res && (
                  <TurnActions
                    turn={turn}
                    response={res}
                    onRetry={
                      isLast && prevUserQuery
                        ? () => sendQuery(prevUserQuery)
                        : undefined
                    }
                    onSaved={(r, c) => markFeedbackSaved(turn.id, r, c)}
                  />
                )}
              </li>
            )
          })}

          {pending && (
            <li>
              <CopilotWorkLine pendingSince={pendingSince} />
            </li>
          )}
          <div ref={scrollEndRef} />
        </ol>

        <div className="sticky bottom-0 z-10 mt-auto bg-background pt-3 pb-2">
          <Composer
            autoFocus
            inputRef={composerRef}
            draft={draft}
            onChange={setDraft}
            onSend={() => sendQuery(draft)}
            busy={pending}
          />
          <p className="mt-1.5 text-center text-[11px] text-muted-foreground tabular-nums">
            {AI_LABEL}
            {draft.length > 1600 ? ` · ${draft.length}/2.000` : ""}
          </p>
        </div>
      </div>
    </div>
  )
}
