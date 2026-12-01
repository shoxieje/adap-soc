import { useMutation } from "@tanstack/react-query"
import {
  BookOpen,
  Check,
  Clock,
  Database,
  Info,
  Loader2,
  MessageSquare,
  RotateCcw,
  Send,
  ShieldAlert,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Wrench,
  X,
} from "lucide-react"
import { type FormEvent, useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import { sendChatFeedback, sendChatMessage } from "@/api/ekyc"
import type {
  ChatCitation,
  ChatFeedbackRating,
  ChatResponse,
  ChatStatus,
  ChatStructuredTable,
} from "@/api/types"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Separator } from "@/components/ui/separator"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"
import {
  formatTableCell,
  getOrCreateCopilotSessionId,
  parseInlineTokens,
  parseMarkdownBlocks,
  resetCopilotSessionId,
} from "./copilotState"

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

const STARTER_PROMPTS = [
  "Tóm tắt cảnh báo rửa tiền và cơ cấu kênh ngày gần nhất",
  "Giải thích luật PASS_THROUGH và cho biết có tự khóa tài khoản không?",
  "Kiểm tra trôi mô hình (PSI > 0.2) và các cụm mạng lưới đang mở",
]

const STATUS_BADGE: Record<
  ChatStatus,
  {
    label: string
    variant: "secondary" | "outline" | "destructive"
    className?: string
  }
> = {
  ok: { label: "Đã xác thực nguồn", variant: "secondary" },
  empty: {
    label: "Không có dữ liệu",
    variant: "outline",
    className: "border-muted-foreground/40 text-muted-foreground",
  },
  refused: {
    label: "Bị chặn bởi Guardrail",
    variant: "destructive",
  },
  error: {
    label: "Lỗi xử lý",
    variant: "destructive",
  },
}

function InlineText({ text }: { text: string }) {
  const tokens = parseInlineTokens(text)
  return (
    <>
      {tokens.map((tok, i) => {
        const key = `${tok.kind}-${i}`
        if (tok.kind === "bold") {
          return (
            <strong key={key} className="font-semibold text-foreground">
              {tok.value}
            </strong>
          )
        }
        if (tok.kind === "code") {
          return (
            <code
              key={key}
              className="rounded bg-muted px-1 py-0.5 font-mono text-[11px] text-foreground"
            >
              {tok.value}
            </code>
          )
        }
        if (tok.kind === "italic") {
          return (
            <em key={key} className="text-muted-foreground italic">
              {tok.value}
            </em>
          )
        }
        return <span key={key}>{tok.value}</span>
      })}
    </>
  )
}

function SafeMarkdown({ content }: { content: string }) {
  const blocks = parseMarkdownBlocks(content)
  return (
    <div className="flex flex-col gap-2 text-[13px] leading-relaxed text-foreground/90">
      {blocks.map((block, idx) => {
        const key = `${block.kind}-${idx}`
        if (block.kind === "heading") {
          return (
            <h4
              key={key}
              className={cn(
                "font-semibold text-foreground",
                block.level === 1
                  ? "text-sm"
                  : block.level === 2
                    ? "text-[13.5px]"
                    : "text-[13px]",
              )}
            >
              <InlineText text={block.text} />
            </h4>
          )
        }
        if (block.kind === "list") {
          return (
            <ul key={key} className="list-disc space-y-1 pl-4">
              {block.items.map((item, j) => (
                <li key={`${key}-${j}`}>
                  <InlineText text={item} />
                </li>
              ))}
            </ul>
          )
        }
        return (
          <p key={key}>
            <InlineText text={block.text} />
          </p>
        )
      })}
    </div>
  )
}

function StructuredTableCard({ table }: { table: ChatStructuredTable }) {
  return (
    <div className="mt-2.5 overflow-hidden rounded-md border bg-background">
      <div className="border-b bg-muted/40 px-3 py-1.5 text-[11px] font-medium text-foreground">
        {table.title}
      </div>
      <Table>
        <TableHeader>
          <TableRow>
            {table.columns.map((col) => (
              <TableHead
                key={col.key}
                className={cn(
                  "h-8 px-2.5 text-[11px]",
                  col.align === "right" && "text-right",
                )}
              >
                {col.label}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {table.rows.map((row, rowIdx) => (
            <TableRow key={rowIdx}>
              {table.columns.map((col) => (
                <TableCell
                  key={col.key}
                  className={cn(
                    "px-2.5 py-1.5 text-[12px]",
                    col.align === "right" && "text-right tabular-nums",
                  )}
                >
                  {formatTableCell(row[col.key])}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

function CitationIcon({ type }: { type: ChatCitation["source_type"] }) {
  if (type === "db_analytics") return <Database className="size-3 shrink-0" />
  if (type === "aml_rule") return <ShieldAlert className="size-3 shrink-0" />
  return <BookOpen className="size-3 shrink-0" />
}

function FeedbackBar({
  messageId,
  initial,
  onSaved,
}: {
  messageId: string
  initial?: ChatTurn["feedback"]
  onSaved: (rating: ChatFeedbackRating, comment: string) => void
}) {
  const [selected, setSelected] = useState<ChatFeedbackRating | null>(
    initial?.rating ?? null,
  )
  const [comment, setComment] = useState(initial?.comment ?? "")
  const [showComment, setShowComment] = useState(false)

  const feedbackMutation = useMutation({
    mutationFn: sendChatFeedback,
    onSuccess: (res, vars) => {
      if (res.saved) {
        onSaved(vars.rating, vars.comment ?? "")
        setShowComment(false)
        toast.success("Đã ghi nhận đánh giá cho câu trả lời.")
      }
    },
    onError: () => {
      toast.error("Không thể gửi đánh giá. Vui lòng thử lại.")
    },
  })

  if (initial?.saved) {
    return (
      <div className="mt-2 flex items-center gap-1.5 text-[11px] text-muted-foreground">
        <Check className="size-3 text-emerald-600" />
        <span>
          Đã đánh giá: {initial.rating === "up" ? "Hữu ích" : "Cần cải thiện"}
          {initial.comment ? ` — "${initial.comment}"` : ""}
        </span>
      </div>
    )
  }

  const pick = (rating: ChatFeedbackRating) => {
    setSelected(rating)
    setShowComment(true)
  }

  const submit = () => {
    if (!selected) return
    feedbackMutation.mutate({
      message_id: messageId,
      rating: selected,
      comment: comment.trim() || null,
    })
  }

  return (
    <div className="mt-2 flex flex-col gap-2">
      <div className="flex items-center gap-1">
        <span className="mr-1 text-[11px] text-muted-foreground">
          Đánh giá:
        </span>
        <Button
          type="button"
          size="sm"
          variant={selected === "up" ? "secondary" : "ghost"}
          className="h-6 px-2 text-[11px]"
          aria-label="Hữu ích"
          onClick={() => pick("up")}
        >
          <ThumbsUp className="size-3" />
        </Button>
        <Button
          type="button"
          size="sm"
          variant={selected === "down" ? "secondary" : "ghost"}
          className="h-6 px-2 text-[11px]"
          aria-label="Chưa chính xác"
          onClick={() => pick("down")}
        >
          <ThumbsDown className="size-3" />
        </Button>
      </div>
      {showComment && selected && (
        <div className="flex flex-col gap-1.5 rounded-md border bg-background p-2">
          <Textarea
            rows={2}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Nhận xét thêm (không bắt buộc, vd: thiếu chi tiết kênh, cần rõ ngưỡng...)"
            className="min-h-[52px] text-xs"
            maxLength={1000}
          />
          <div className="flex items-center justify-end gap-1.5">
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="h-7 text-xs"
              onClick={() => {
                setShowComment(false)
                setSelected(null)
              }}
            >
              Huỷ
            </Button>
            <Button
              type="button"
              size="sm"
              className="h-7 text-xs"
              disabled={feedbackMutation.isPending}
              onClick={submit}
            >
              {feedbackMutation.isPending && (
                <Loader2 className="mr-1 size-3 animate-spin" />
              )}
              Gửi đánh giá
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}

/** Floating mini AML Reviewer Copilot drawer mounted across all staff screens (`APP === "staff"`). */
export function MiniChatbot() {
  const [open, setOpen] = useState(false)
  const [sessionId, setSessionId] = useState(() =>
    getOrCreateCopilotSessionId(),
  )
  const [turns, setTurns] = useState<ChatTurn[]>([])
  const [draft, setDraft] = useState("")
  const scrollEndRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (open && turns.length > 0) {
      scrollEndRef.current?.scrollIntoView({ behavior: "smooth" })
    }
  }, [open, turns.length])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false)
      }
    }
    window.addEventListener("keydown", onKeyDown)
    return () => window.removeEventListener("keydown", onKeyDown)
  }, [open])

  const chatMutation = useMutation({
    mutationFn: sendChatMessage,
    onSuccess: (res) => {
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
    onError: () => {
      const errId = `err-${crypto.randomUUID()}`
      const errMsg =
        "Không thể kết nối tới AML Reviewer Copilot. Vui lòng kiểm tra phiên đăng nhập hoặc thử lại sau."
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
            structured_table: null,
            citations: [],
            tools_called: [],
            latency_ms: 0,
          },
        },
      ])
    },
  })

  const sendQuery = (raw: string) => {
    const query = raw.trim()
    if (!query || chatMutation.isPending) return
    setTurns((prev) => [
      ...prev,
      { id: `u-${crypto.randomUUID()}`, role: "user", content: query },
    ])
    setDraft("")
    chatMutation.mutate({ session_id: sessionId, query })
  }

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    sendQuery(draft)
  }

  const handleNewChat = () => {
    const next = resetCopilotSessionId()
    setSessionId(next)
    setTurns([])
    setDraft("")
    toast.message("Đã tạo phiên hội thoại mới.")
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

  return (
    <>
      {!open && (
        <Button
          type="button"
          onClick={() => setOpen(true)}
          className="fixed right-5 bottom-5 z-40 h-11 gap-2 rounded-full px-4 shadow-lg"
          aria-label="Mở AML Reviewer Copilot"
        >
          <Sparkles className="size-4" />
          <span className="text-[13px] font-medium">Trợ lý AML</span>
        </Button>
      )}

      {open && (
        <aside
          aria-label="AML Reviewer Copilot"
          className="fixed inset-y-0 right-0 z-50 flex w-full max-w-lg flex-col border-l bg-background shadow-2xl"
        >
          <header className="flex shrink-0 items-center justify-between border-b px-4 py-3">
            <div className="flex items-center gap-2">
              <div className="flex size-7 items-center justify-center rounded-md bg-primary/10 text-primary">
                <Sparkles className="size-4" />
              </div>
              <div className="flex flex-col">
                <span className="text-sm font-semibold leading-tight">
                  AML Reviewer Copilot
                </span>
                <span className="text-[11px] text-muted-foreground">
                  Chỉ đọc (Read-only · D-008) · 100% Tool Calling
                </span>
              </div>
            </div>
            <div className="flex items-center gap-1">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="h-8 gap-1 px-2 text-xs text-muted-foreground"
                onClick={handleNewChat}
                title="Bắt đầu cuộc hội thoại mới"
              >
                <RotateCcw className="size-3.5" />
                <span>Mới</span>
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="size-8"
                onClick={() => setOpen(false)}
                aria-label="Đóng AML Reviewer Copilot"
              >
                <X className="size-4" />
              </Button>
            </div>
          </header>

          <div className="flex-1 overflow-y-auto px-4 py-4">
            {turns.length === 0 ? (
              <div className="flex flex-col gap-4 py-6">
                <div className="rounded-lg border bg-muted/30 p-3.5 text-xs leading-relaxed text-muted-foreground">
                  <div className="mb-1.5 flex items-center gap-1.5 font-medium text-foreground">
                    <MessageSquare className="size-3.5" />
                    <span>Phạm vi hỗ trợ thẩm định viên</span>
                  </div>
                  <ul className="list-disc space-y-1 pl-4">
                    <li>
                      Tóm tắt số lượng, giá trị giao dịch/cảnh báo AML theo ngày
                      hoặc khoảng thời gian (`fx_v1` USD & nguyên tệ).
                    </li>
                    <li>
                      Phân tích xu hướng, kênh thanh toán, luật tốc độ, drift
                      (`PSI &gt; 0.2`) và tổng quan cụm mạng lưới.
                    </li>
                    <li>
                      Tra cứu quy chuẩn AML (`T1`, `RAPID_FAN_OUT`,
                      `PASS_THROUGH`...) và thuật ngữ nghiệp vụ ngân hàng.
                    </li>
                  </ul>
                </div>

                <div className="flex flex-col gap-1.5">
                  <span className="text-[11px] font-medium text-muted-foreground">
                    Câu hỏi gợi ý
                  </span>
                  {STARTER_PROMPTS.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      onClick={() => sendQuery(prompt)}
                      className="rounded-md border px-3 py-2 text-left text-xs text-foreground/90 transition-colors hover:bg-muted"
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="flex flex-col gap-4">
                {turns.map((turn) => {
                  if (turn.role === "user") {
                    return (
                      <div key={turn.id} className="flex justify-end">
                        <div className="max-w-[85%] rounded-lg bg-primary px-3 py-2 text-[13px] leading-relaxed text-primary-foreground">
                          {turn.content}
                        </div>
                      </div>
                    )
                  }

                  const res = turn.response
                  const status = res?.status ?? "ok"
                  const badge = STATUS_BADGE[status]
                  const isRefused = status === "refused"

                  return (
                    <div key={turn.id} className="flex flex-col gap-1">
                      <div
                        className={cn(
                          "rounded-lg border p-3",
                          isRefused
                            ? "border-destructive/40 bg-destructive/5"
                            : status === "empty"
                              ? "border-muted-foreground/30 bg-muted/20"
                              : "bg-muted/30",
                        )}
                      >
                        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                          <Badge
                            variant={badge.variant}
                            className={cn("text-[10px]", badge.className)}
                          >
                            {isRefused && (
                              <ShieldAlert className="mr-1 size-3" />
                            )}
                            {status === "empty" && (
                              <Info className="mr-1 size-3" />
                            )}
                            {badge.label}
                          </Badge>
                          {res && res.latency_ms > 0 && (
                            <span className="inline-flex items-center gap-1 text-[10px] text-muted-foreground tabular-nums">
                              <Clock className="size-3" />
                              {res.latency_ms} ms
                            </span>
                          )}
                        </div>

                        <SafeMarkdown content={turn.content} />

                        {res?.structured_table && (
                          <StructuredTableCard table={res.structured_table} />
                        )}

                        {res && res.citations.length > 0 && (
                          <div className="mt-3 flex flex-col gap-1.5">
                            <span className="text-[11px] font-medium text-muted-foreground">
                              Nguồn trích dẫn ({res.citations.length})
                            </span>
                            <div className="flex flex-col gap-1">
                              {res.citations.map((c, idx) => (
                                <div
                                  key={`${c.source_id}-${idx}`}
                                  className="flex items-start gap-2 rounded border bg-background px-2.5 py-1.5 text-[11px]"
                                >
                                  <span className="mt-0.5 text-muted-foreground">
                                    <CitationIcon type={c.source_type} />
                                  </span>
                                  <div className="min-w-0 flex-1">
                                    <div className="font-medium text-foreground">
                                      {c.label}{" "}
                                      <span className="font-mono text-[10px] text-muted-foreground">
                                        [{c.source_id}]
                                      </span>
                                    </div>
                                    <div className="truncate font-mono text-[10px] text-muted-foreground">
                                      {c.source_type === "banking_glossary" &&
                                      c.reference.startsWith("https://") ? (
                                        <a
                                          className="underline"
                                          href={c.reference}
                                          target="_blank"
                                          rel="noreferrer"
                                        >
                                          {c.reference}
                                        </a>
                                      ) : (
                                        c.reference
                                      )}
                                    </div>
                                  </div>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}

                        {res && res.tools_called.length > 0 && (
                          <div className="mt-2.5 flex flex-wrap items-center gap-1">
                            <Wrench className="size-3 text-muted-foreground" />
                            {res.tools_called.map((tc, idx) => (
                              <span
                                key={`${tc.name}-${idx}`}
                                className="rounded bg-background px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground ring-1 ring-border"
                              >
                                {tc.name} ({tc.status} · {tc.latency_ms}ms)
                              </span>
                            ))}
                          </div>
                        )}

                        {res && status !== "error" && (
                          <>
                            <Separator className="my-2.5" />
                            <FeedbackBar
                              messageId={res.message_id}
                              initial={turn.feedback}
                              onSaved={(rating, comment) =>
                                markFeedbackSaved(turn.id, rating, comment)
                              }
                            />
                          </>
                        )}
                      </div>
                    </div>
                  )
                })}

                {chatMutation.isPending && (
                  <div className="flex items-center gap-2 rounded-lg border bg-muted/20 px-3 py-2.5 text-xs text-muted-foreground">
                    <Loader2 className="size-3.5 animate-spin" />
                    <span>Đang kiểm tra Guardrail & truy vấn Tool AML...</span>
                  </div>
                )}
                <div ref={scrollEndRef} />
              </div>
            )}
          </div>

          <form
            onSubmit={handleSubmit}
            className="shrink-0 border-t bg-background p-3"
          >
            <div className="flex gap-2">
              <Textarea
                rows={2}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault()
                    sendQuery(draft)
                  }
                }}
                placeholder="Hỏi số liệu cảnh báo, xu hướng kênh, quy chuẩn AML..."
                className="min-h-[44px] resize-none text-[13px]"
                maxLength={2000}
                disabled={chatMutation.isPending}
              />
              <Button
                type="submit"
                size="icon"
                className="size-11 shrink-0"
                disabled={!draft.trim() || chatMutation.isPending}
                aria-label="Gửi câu hỏi"
              >
                <Send className="size-4" />
              </Button>
            </div>
            <div className="mt-1.5 flex items-center justify-between text-[10px] text-muted-foreground">
              <span>Phiên: {sessionId.slice(0, 8)}</span>
              <span>Enter để gửi · Shift+Enter xuống dòng</span>
            </div>
          </form>
        </aside>
      )}
    </>
  )
}
