import { useMutation } from "@tanstack/react-query"
import {
  Activity,
  ArrowUp,
  ArrowUpRight,
  BarChart3,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronDown,
  Copy,
  Database,
  FileSearch,
  Flame,
  Info,
  ListChecks,
  Loader2,
  PieChart,
  Plus,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  TrendingUp,
  Wrench,
  X,
  XCircle,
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
  ChatToolCall,
} from "@/api/types"
import { Button } from "@/components/ui/button"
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
  describeCopilotTool,
  describeToolStatus,
  formatDuration,
  formatTableCell,
  getOrCreateCopilotSessionId,
  parseInlineTokens,
  parseMarkdownBlocks,
  resetCopilotSessionId,
  THINKING_STAGES,
} from "./copilotState"

interface ChatTurn {
  id: string
  role: "user" | "assistant"
  content: string
  response?: ChatResponse
  elapsedMs?: number
  feedback?: {
    rating: ChatFeedbackRating
    comment: string
    saved: boolean
  }
}

interface StarterPrompt {
  label: string
  hint: string
  query: string
  toolKey: string
}

const STARTER_PROMPTS: readonly StarterPrompt[] = [
  {
    label: "Tóm tắt cảnh báo mới nhất",
    hint: "Tổng cảnh báo, tỷ lệ & khối lượng USD (fx_v1)",
    query: "Tóm tắt cảnh báo rửa tiền và cơ cấu kênh ngày gần nhất",
    toolKey: "get_aml_summary",
  },
  {
    label: "Giải thích quy chuẩn PASS_THROUGH",
    hint: "Ngưỡng kích hoạt thật & nguyên tắc D-008",
    query:
      "Giải thích luật PASS_THROUGH và cho biết có tự khóa tài khoản không?",
    toolKey: "get_aml_rule_detail",
  },
  {
    label: "Xu hướng & luật nổi bật",
    hint: "So sánh biến động và tìm luật xuất hiện nhiều nhất",
    query:
      "So sánh xu hướng cảnh báo từ 2022-09-07 đến 2022-09-10, rồi giải thích luật tốc độ xuất hiện nhiều nhất",
    toolKey: "get_aml_trends",
  },
  {
    label: "Kiểm tra Drift & cụm mạng lưới",
    hint: "Chỉ số PSI > 0.2 và các cụm cảnh báo đang mở",
    query: "Kiểm tra trôi mô hình (PSI > 0.2) và các cụm mạng lưới đang mở",
    toolKey: "get_aml_drift_and_network_overview",
  },
]

function ToolIcon({
  name,
  className = "size-3.5",
}: {
  name: string
  className?: string
}) {
  switch (name) {
    case "get_aml_summary":
      return <BarChart3 className={className} />
    case "get_aml_trends":
      return <TrendingUp className={className} />
    case "get_top_flagged_rules":
      return <Flame className={className} />
    case "get_channel_and_currency_breakdown":
      return <PieChart className={className} />
    case "get_aml_drift_and_network_overview":
      return <Activity className={className} />
    case "list_aml_rules":
      return <ListChecks className={className} />
    case "get_aml_rule_detail":
      return <FileSearch className={className} />
    case "get_legal_article":
    case "search_legal_articles":
    case "list_legal_documents":
    case "lookup_banking_term":
      return <BookOpen className={className} />
    default:
      return <Wrench className={className} />
  }
}

function CitationIcon({ type }: { type: ChatCitation["source_type"] }) {
  if (type === "db_analytics") return <Database className="size-3.5 shrink-0" />
  if (type === "aml_rule") return <ShieldAlert className="size-3.5 shrink-0" />
  return <BookOpen className="size-3.5 shrink-0" />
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
              className="rounded-md bg-muted px-1.5 py-0.5 font-mono text-[11.5px] text-foreground"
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
    <div className="flex flex-col gap-2.5 text-[13.5px] leading-[1.68] text-foreground/95">
      {blocks.map((block, idx) => {
        const key = `${block.kind}-${idx}`
        if (block.kind === "heading") {
          return (
            <h4
              key={key}
              className={cn(
                "mt-1 font-semibold tracking-tight text-foreground",
                block.level === 1
                  ? "text-[15px]"
                  : block.level === 2
                    ? "text-[14px]"
                    : "text-[13.5px]",
              )}
            >
              <InlineText text={block.text} />
            </h4>
          )
        }
        if (block.kind === "list") {
          return (
            <ul key={key} className="list-disc space-y-1.5 pl-4.5">
              {block.items.map((item, j) => (
                <li
                  key={`${key}-${j}`}
                  className="marker:text-muted-foreground"
                >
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
    <div className="mt-3 overflow-hidden rounded-xl border border-border/80 bg-background shadow-xs">
      <div className="flex items-center justify-between border-b bg-muted/30 px-3.5 py-2 text-[11.5px] font-medium text-foreground">
        <span>{table.title}</span>
        <span className="text-[10.5px] text-muted-foreground tabular-nums">
          {table.rows.length} dòng
        </span>
      </div>
      <div className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              {table.columns.map((col) => (
                <TableHead
                  key={col.key}
                  className={cn(
                    "h-8 px-3 text-[11px] font-medium text-muted-foreground",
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
              <TableRow key={rowIdx} className="hover:bg-muted/25">
                {table.columns.map((col) => (
                  <TableCell
                    key={col.key}
                    className={cn(
                      "px-3 py-2 text-[12px]",
                      col.align === "right" && "text-right tabular-nums",
                      col.key === "text" &&
                        "min-w-64 max-w-prose align-top whitespace-pre-wrap",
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
    </div>
  )
}

/** Live thinking disclosure (beUI / ChatGPT / Gemini style) while waiting for API response. */
function LiveThinkingDisclosure({ startedAt }: { startedAt: number }) {
  const [expanded, setExpanded] = useState(true)
  const [elapsedMs, setElapsedMs] = useState(0)

  useEffect(() => {
    const timer = window.setInterval(() => {
      setElapsedMs(Date.now() - startedAt)
    }, 100)
    return () => window.clearInterval(timer)
  }, [startedAt])

  // Advance calmly through the honest 4-stage backend pipeline while HTTP is in flight.
  const activeStage = Math.min(
    THINKING_STAGES.length - 1,
    Math.floor(elapsedMs / 450),
  )
  const current = THINKING_STAGES[activeStage]

  return (
    <div className="flex items-start gap-3">
      <div className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full border border-border/80 bg-background text-foreground shadow-xs">
        <Sparkles className="size-3.5 animate-pulse" />
      </div>
      <div className="min-w-0 flex-1">
        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          aria-expanded={expanded}
          className="group inline-flex max-w-full items-center gap-2 rounded-full px-2.5 py-1 text-left text-[12.5px] transition-colors hover:bg-muted/60"
        >
          <Loader2 className="size-3.5 shrink-0 animate-spin text-muted-foreground" />
          <span className="copilot-shimmer-text truncate font-medium">
            {current.title}...
          </span>
          <span className="shrink-0 text-[11px] text-muted-foreground tabular-nums">
            {formatDuration(elapsedMs)}
          </span>
          <ChevronDown
            className={cn(
              "size-3.5 shrink-0 text-muted-foreground transition-transform duration-200",
              expanded && "rotate-180",
            )}
          />
        </button>

        {expanded && (
          <div className="mt-2 ml-3 border-l border-border/80 pl-4">
            <div className="flex flex-col gap-2.5 py-0.5">
              {THINKING_STAGES.map((stage, idx) => {
                const isDone = idx < activeStage
                const isActive = idx === activeStage
                return (
                  <div
                    key={stage.id}
                    className={cn(
                      "flex items-start gap-2.5 transition-opacity duration-200",
                      !isDone && !isActive && "opacity-45",
                    )}
                  >
                    <span className="mt-0.5 shrink-0">
                      {isDone ? (
                        <CheckCircle2 className="size-3.5 text-emerald-600 dark:text-emerald-400" />
                      ) : isActive ? (
                        <Loader2 className="size-3.5 animate-spin text-foreground" />
                      ) : (
                        <span className="mt-1 block size-2 rounded-full bg-muted-foreground/40" />
                      )}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div
                        className={cn(
                          "text-[12px] leading-snug font-medium",
                          isActive
                            ? "text-foreground"
                            : "text-muted-foreground",
                        )}
                      >
                        {stage.title}
                      </div>
                      <div className="mt-0.5 text-[11.5px] leading-relaxed text-muted-foreground">
                        {stage.detail}
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

function ToolStatusDot({ status }: { status: ChatToolCall["status"] }) {
  if (status === "ok") {
    return (
      <CheckCircle2 className="size-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
    )
  }
  if (status === "error") {
    return <XCircle className="size-3.5 shrink-0 text-destructive" />
  }
  return (
    <Info className="size-3.5 shrink-0 text-amber-600 dark:text-amber-400" />
  )
}

/** Collapsible Agent Reasoning & Tool Execution Timeline (beUI / ChatGPT / Gemini style). */
function AgentActivityDisclosure({
  response,
  elapsedMs,
}: {
  response: ChatResponse
  elapsedMs?: number
}) {
  const [expanded, setExpanded] = useState(false)
  const toolCount = response.tools_called.length
  const totalMs =
    response.latency_ms > 0 ? response.latency_ms : (elapsedMs ?? 0)
  const isRefused = response.status === "refused"
  const isError = response.status === "error"

  const summaryLabel = isRefused
    ? `Guardrail đã chặn${totalMs > 0 ? ` trong ${formatDuration(totalMs)}` : ""} · 0 công cụ`
    : isError && toolCount === 0
      ? "Không thể hoàn tất truy vấn"
      : `Đã suy nghĩ${totalMs > 0 ? ` trong ${formatDuration(totalMs)}` : ""}${
          toolCount > 0 ? ` · ${toolCount} công cụ` : ""
        }`

  return (
    <div className="mb-2">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        aria-expanded={expanded}
        className={cn(
          "inline-flex max-w-full items-center gap-2 rounded-full border border-transparent px-2.5 py-1 text-left text-[12px] transition-colors",
          expanded
            ? "border-border/80 bg-muted/60 text-foreground"
            : "text-muted-foreground hover:bg-muted/50 hover:text-foreground",
        )}
      >
        {isRefused ? (
          <ShieldAlert className="size-3.5 shrink-0 text-destructive" />
        ) : (
          <ShieldCheck className="size-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
        )}
        <span className="truncate font-medium">{summaryLabel}</span>
        {toolCount > 0 && !expanded && (
          <span className="hidden items-center gap-1 sm:inline-flex">
            {response.tools_called.slice(0, 3).map((tc, idx) => (
              <span
                key={`${tc.name}-${idx}`}
                className={cn(
                  "size-1.5 rounded-full",
                  tc.status === "ok"
                    ? "bg-emerald-500"
                    : tc.status === "error"
                      ? "bg-destructive"
                      : "bg-amber-500",
                )}
              />
            ))}
          </span>
        )}
        <ChevronDown
          className={cn(
            "size-3.5 shrink-0 opacity-70 transition-transform duration-200",
            expanded && "rotate-180",
          )}
        />
      </button>

      {expanded && (
        <div className="mt-2 ml-2.5 border-l border-border/80 pl-3.5">
          <div className="flex flex-col gap-2 py-1">
            {/* Step 1: Input Guardrail */}
            <div className="flex items-start gap-2.5 rounded-lg bg-muted/30 px-2.5 py-2">
              {isRefused ? (
                <ShieldAlert className="mt-0.5 size-3.5 shrink-0 text-destructive" />
              ) : (
                <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
              )}
              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[12px] font-medium text-foreground">
                    Guardrail đầu vào (2C)
                  </span>
                  <span
                    className={cn(
                      "rounded-full px-1.5 py-0.5 text-[10px] font-medium",
                      isRefused
                        ? "bg-destructive/15 text-destructive"
                        : "bg-emerald-500/15 text-emerald-700 dark:text-emerald-400",
                    )}
                  >
                    {isRefused ? "Đã chặn" : "Hợp lệ"}
                  </span>
                </div>
                <p className="mt-0.5 text-[11.5px] leading-relaxed text-muted-foreground">
                  {isRefused
                    ? "Yêu cầu nằm ngoài phạm vi chỉ đọc AML (D-008) hoặc vi phạm chính sách an toàn nên bị từ chối trước khi gọi công cụ."
                    : "Xác thực câu hỏi thuộc phạm vi nghiệp vụ AML, không chứa prompt injection hay thông tin định danh nhạy cảm (PII)."}
                </p>
              </div>
            </div>

            {/* Step 2..N: Each Tool Called with Human-Readable Purpose */}
            {response.tools_called.map((tc, idx) => {
              const info = describeCopilotTool(tc.name)
              const st = describeToolStatus(tc.status)
              return (
                <div
                  key={`${tc.name}-${idx}`}
                  className="rounded-lg border border-border/70 bg-background p-2.5 shadow-2xs"
                >
                  <div className="flex items-start gap-2.5">
                    <div className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-md bg-muted text-foreground/80">
                      <ToolIcon name={tc.name} className="size-3.5" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <span className="text-[12px] font-semibold text-foreground">
                          {info.title}
                        </span>
                        <div className="inline-flex items-center gap-1.5 text-[10.5px]">
                          <ToolStatusDot status={tc.status} />
                          <span
                            className={cn(
                              "font-medium",
                              st.tone === "ok"
                                ? "text-emerald-700 dark:text-emerald-400"
                                : st.tone === "error"
                                  ? "text-destructive"
                                  : "text-amber-700 dark:text-amber-400",
                            )}
                          >
                            {st.label}
                          </span>
                          <span className="text-muted-foreground tabular-nums">
                            · {formatDuration(tc.latency_ms)}
                          </span>
                        </div>
                      </div>
                      <p className="mt-1 text-[11.5px] leading-relaxed text-muted-foreground">
                        {info.purpose}
                      </p>
                      <div className="mt-1.5 flex items-center gap-1.5">
                        <span className="rounded bg-muted/70 px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                          {tc.name}
                        </span>
                        <span className="text-[10px] text-muted-foreground">
                          {info.category === "knowledge"
                            ? "Công cụ kiến thức 2B (đọc mã nguồn)"
                            : info.category === "analytics"
                              ? "Công cụ phân tích 2A (chỉ đọc)"
                              : "Công cụ hệ thống"}
                        </span>
                      </div>
                    </div>
                  </div>
                </div>
              )
            })}

            {/* Final Step: Output Guardrail */}
            {!isRefused && (
              <div className="flex items-start gap-2.5 rounded-lg bg-muted/30 px-2.5 py-2">
                {response.status === "ok" ? (
                  <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
                ) : (
                  <Info className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
                )}
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[12px] font-medium text-foreground">
                      Kiểm duyệt đầu ra & đối chiếu nguồn
                    </span>
                    <span className="text-[10.5px] text-muted-foreground">
                      {response.citations.length} nguồn
                    </span>
                  </div>
                  <p className="mt-0.5 text-[11.5px] leading-relaxed text-muted-foreground">
                    {response.status === "ok"
                      ? "Toàn bộ số liệu và nội dung đã được đối chiếu khớp với dữ liệu trả về từ công cụ (0% bịa số · chỉ đọc D-008)."
                      : response.status === "empty"
                        ? "Công cụ không ghi nhận dữ liệu khớp bộ lọc hoặc mã tra cứu; hệ thống không tự suy diễn."
                        : "Đã xảy ra lỗi khi truy vấn hoặc xác thực phản hồi."}
                  </p>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

function SourcesDisclosure({ citations }: { citations: ChatCitation[] }) {
  const [open, setOpen] = useState(false)
  if (citations.length === 0) return null

  return (
    <div className="mt-2">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-expanded={open}
        className="inline-flex items-center gap-1.5 rounded-full border border-border/80 bg-background px-2.5 py-1 text-[11px] font-medium text-muted-foreground transition-colors hover:bg-muted/60 hover:text-foreground"
      >
        <Database className="size-3" />
        <span>Nguồn ({citations.length})</span>
        <ChevronDown
          className={cn(
            "size-3 transition-transform duration-200",
            open && "rotate-180",
          )}
        />
      </button>

      {open && (
        <div className="mt-2 flex flex-col gap-1.5">
          {citations.map((c, idx) => (
            <div
              key={`${c.source_id}-${idx}`}
              className="flex items-start gap-2.5 rounded-lg border border-border/70 bg-muted/25 px-3 py-2 text-[11.5px]"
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
                <div className="truncate font-mono text-[10.5px] text-muted-foreground">
                  {(c.source_type === "banking_glossary" ||
                    c.source_type === "legal_document") &&
                  c.reference.startsWith("https://") ? (
                    <a
                      className="underline hover:text-foreground"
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
      )}
    </div>
  )
}

function MessageActionBar({
  messageId,
  content,
  status,
  initial,
  onSaved,
}: {
  messageId: string
  content: string
  status: ChatStatus
  initial?: ChatTurn["feedback"]
  onSaved: (rating: ChatFeedbackRating, comment: string) => void
}) {
  const [copied, setCopied] = useState(false)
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

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(content)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      toast.error("Không thể sao chép nội dung.")
    }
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
    <div className="mt-2.5 flex flex-col gap-2">
      <div className="flex items-center gap-1">
        <Button
          type="button"
          size="icon"
          variant="ghost"
          className="size-7 rounded-md text-muted-foreground hover:text-foreground"
          aria-label="Sao chép câu trả lời"
          title="Sao chép"
          onClick={handleCopy}
        >
          {copied ? (
            <Check className="size-3.5 text-emerald-600" />
          ) : (
            <Copy className="size-3.5" />
          )}
        </Button>

        {status !== "error" && !initial?.saved && (
          <>
            <Button
              type="button"
              size="icon"
              variant={selected === "up" ? "secondary" : "ghost"}
              className="size-7 rounded-md text-muted-foreground hover:text-foreground"
              aria-label="Hữu ích"
              title="Hữu ích"
              onClick={() => pick("up")}
            >
              <ThumbsUp className="size-3.5" />
            </Button>
            <Button
              type="button"
              size="icon"
              variant={selected === "down" ? "secondary" : "ghost"}
              className="size-7 rounded-md text-muted-foreground hover:text-foreground"
              aria-label="Chưa chính xác"
              title="Chưa chính xác"
              onClick={() => pick("down")}
            >
              <ThumbsDown className="size-3.5" />
            </Button>
          </>
        )}

        {initial?.saved && (
          <span className="ml-1 inline-flex items-center gap-1 text-[11px] text-muted-foreground">
            <Check className="size-3 text-emerald-600" />
            {initial.rating === "up" ? "Hữu ích" : "Cần cải thiện"}
          </span>
        )}
      </div>

      {showComment && selected && !initial?.saved && (
        <div className="flex flex-col gap-2 rounded-xl border bg-muted/25 p-2.5">
          <Textarea
            rows={2}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Nhận xét thêm (không bắt buộc, vd: thiếu chi tiết kênh, cần rõ ngưỡng...)"
            className="min-h-[52px] resize-none bg-background text-xs"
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

/** Floating AML Reviewer Copilot drawer (beUI / ChatGPT / Gemini style) for `APP === "staff"`. */
export function MiniChatbot() {
  const [open, setOpen] = useState(false)
  const [sessionId, setSessionId] = useState(() =>
    getOrCreateCopilotSessionId(),
  )
  const [turns, setTurns] = useState<ChatTurn[]>([])
  const [draft, setDraft] = useState("")
  const [pendingSince, setPendingSince] = useState<number | null>(null)
  const scrollEndRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (open && (turns.length > 0 || pendingSince !== null)) {
      scrollEndRef.current?.scrollIntoView({ behavior: "smooth" })
    }
  }, [open, turns.length, pendingSince])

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
      const elapsedMs = pendingSince ? Date.now() - pendingSince : undefined
      setPendingSince(null)
      setTurns((prev) => [
        ...prev,
        {
          id: res.message_id,
          role: "assistant",
          content: res.answer_markdown,
          response: res,
          elapsedMs,
        },
      ])
    },
    onError: () => {
      const elapsedMs = pendingSince ? Date.now() - pendingSince : undefined
      setPendingSince(null)
      const errId = `err-${crypto.randomUUID()}`
      const errMsg =
        "Không thể kết nối tới AML Reviewer Copilot. Vui lòng kiểm tra phiên đăng nhập hoặc thử lại sau."
      setTurns((prev) => [
        ...prev,
        {
          id: errId,
          role: "assistant",
          content: errMsg,
          elapsedMs,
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
    setPendingSince(Date.now())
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
    setPendingSince(null)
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
          className="fixed right-5 bottom-5 z-40 h-11 gap-2 rounded-full px-4 shadow-lg transition-transform hover:scale-[1.02]"
          aria-label="Mở AML Reviewer Copilot"
        >
          <span className="relative flex size-2">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75" />
            <span className="relative inline-flex size-2 rounded-full bg-emerald-400" />
          </span>
          <Sparkles className="size-4" />
          <span className="text-[13px] font-medium">Trợ lý AML</span>
        </Button>
      )}

      {open && (
        <aside
          aria-label="AML Reviewer Copilot"
          className="fixed inset-y-0 right-0 z-50 flex w-full max-w-[540px] flex-col border-l border-border/80 bg-background/95 shadow-2xl backdrop-blur-md"
        >
          {/* Minimalist ChatGPT / Gemini Header */}
          <header className="flex shrink-0 items-center justify-between border-b border-border/70 px-4 py-3">
            <div className="flex items-center gap-2.5">
              <div className="flex size-8 items-center justify-center rounded-full border border-border/80 bg-muted/50 text-foreground">
                <Sparkles className="size-4" />
              </div>
              <div className="flex flex-col">
                <div className="flex items-center gap-1.5">
                  <span className="text-[14px] font-semibold leading-tight tracking-tight">
                    AML Copilot
                  </span>
                  <span className="rounded-full bg-muted px-2 py-0.5 text-[10px] font-medium text-muted-foreground">
                    Read-only · D-008
                  </span>
                </div>
                <span className="text-[11px] text-muted-foreground">
                  Phiên {sessionId.slice(0, 8)} · 100% Tool Calling
                </span>
              </div>
            </div>
            <div className="flex items-center gap-1">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="h-8 gap-1 rounded-full px-2.5 text-xs text-muted-foreground hover:text-foreground"
                onClick={handleNewChat}
                title="Bắt đầu cuộc hội thoại mới"
              >
                <Plus className="size-3.5" />
                <span>Mới</span>
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="size-8 rounded-full text-muted-foreground hover:text-foreground"
                onClick={() => setOpen(false)}
                aria-label="Đóng AML Reviewer Copilot"
              >
                <X className="size-4" />
              </Button>
            </div>
          </header>

          {/* Conversation Canvas */}
          <div className="flex-1 overflow-y-auto px-5 py-5">
            {turns.length === 0 ? (
              <div className="flex h-full flex-col justify-center gap-6 py-4">
                <div className="flex flex-col items-center text-center">
                  <div className="mb-3 flex size-12 items-center justify-center rounded-2xl border border-border/80 bg-muted/40 text-foreground shadow-xs">
                    <Sparkles className="size-5" />
                  </div>
                  <h3 className="text-[17px] font-semibold tracking-tight text-foreground">
                    Xin chào, tôi là Trợ lý AML
                  </h3>
                  <p className="mt-1.5 max-w-sm text-[12.5px] leading-relaxed text-muted-foreground">
                    Hỗ trợ thẩm định viên tổng hợp số liệu cảnh báo, phân tích
                    xu hướng, theo dõi PSI & mạng lưới và tra cứu quy chuẩn AML
                    từ mã nguồn.
                  </p>
                </div>

                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {STARTER_PROMPTS.map((item) => (
                    <button
                      key={item.query}
                      type="button"
                      onClick={() => sendQuery(item.query)}
                      className="group flex flex-col justify-between gap-2 rounded-xl border border-border/80 bg-background p-3 text-left transition-all hover:border-foreground/25 hover:bg-muted/35"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex size-7 items-center justify-center rounded-lg bg-muted text-foreground/80">
                          <ToolIcon name={item.toolKey} className="size-3.5" />
                        </span>
                        <ArrowUpRight className="size-3.5 text-muted-foreground/60 transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-foreground" />
                      </div>
                      <div>
                        <div className="text-[12.5px] font-medium text-foreground">
                          {item.label}
                        </div>
                        <div className="mt-0.5 text-[11px] leading-snug text-muted-foreground">
                          {item.hint}
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="flex flex-col gap-6">
                {turns.map((turn) => {
                  if (turn.role === "user") {
                    return (
                      <div key={turn.id} className="flex justify-end">
                        <div className="max-w-[82%] rounded-2xl rounded-br-sm bg-muted px-4 py-2.5 text-[13.5px] leading-relaxed text-foreground">
                          {turn.content}
                        </div>
                      </div>
                    )
                  }

                  const res = turn.response
                  const status = res?.status ?? "ok"
                  const isRefused = status === "refused"
                  const isError = status === "error"

                  return (
                    <div key={turn.id} className="flex items-start gap-3">
                      <div
                        className={cn(
                          "mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full border shadow-xs",
                          isRefused || isError
                            ? "border-destructive/40 bg-destructive/10 text-destructive"
                            : "border-border/80 bg-background text-foreground",
                        )}
                      >
                        {isRefused ? (
                          <ShieldAlert className="size-3.5" />
                        ) : (
                          <Sparkles className="size-3.5" />
                        )}
                      </div>

                      <div className="min-w-0 flex-1">
                        {res && (
                          <AgentActivityDisclosure
                            response={res}
                            elapsedMs={turn.elapsedMs}
                          />
                        )}

                        <div
                          className={cn(
                            isRefused &&
                              "rounded-xl border border-destructive/30 bg-destructive/5 px-3.5 py-2.5",
                            status === "empty" &&
                              "rounded-xl border border-border/80 bg-muted/25 px-3.5 py-2.5",
                          )}
                        >
                          <SafeMarkdown content={turn.content} />
                        </div>

                        {res?.structured_table && (
                          <StructuredTableCard table={res.structured_table} />
                        )}

                        {res && <SourcesDisclosure citations={res.citations} />}

                        {res && (
                          <MessageActionBar
                            messageId={res.message_id}
                            content={turn.content}
                            status={status}
                            initial={turn.feedback}
                            onSaved={(rating, comment) =>
                              markFeedbackSaved(turn.id, rating, comment)
                            }
                          />
                        )}
                      </div>
                    </div>
                  )
                })}

                {chatMutation.isPending && pendingSince !== null && (
                  <LiveThinkingDisclosure startedAt={pendingSince} />
                )}
                <div ref={scrollEndRef} />
              </div>
            )}
          </div>

          {/* ChatGPT / Gemini Rounded Prompt Composer */}
          <form
            onSubmit={handleSubmit}
            className="shrink-0 bg-background px-4 pt-2 pb-3"
          >
            <div className="flex items-end gap-2 rounded-2xl border border-border/90 bg-muted/30 p-2 pl-3.5 shadow-xs transition-all focus-within:border-foreground/30 focus-within:bg-background focus-within:shadow-sm">
              <Textarea
                rows={1}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault()
                    sendQuery(draft)
                  }
                }}
                placeholder="Hỏi Trợ lý AML về cảnh báo, xu hướng, quy chuẩn..."
                className="max-h-32 min-h-[36px] flex-1 resize-none border-0 bg-transparent px-0 py-1.5 text-[13.5px] shadow-none focus-visible:ring-0"
                maxLength={2000}
                disabled={chatMutation.isPending}
              />
              <Button
                type="submit"
                size="icon"
                className="size-8 shrink-0 rounded-full"
                disabled={!draft.trim() || chatMutation.isPending}
                aria-label="Gửi câu hỏi"
              >
                {chatMutation.isPending ? (
                  <Loader2 className="size-4 animate-spin" />
                ) : (
                  <ArrowUp className="size-4" />
                )}
              </Button>
            </div>
            <div className="mt-1.5 flex items-center justify-between px-1 text-[10.5px] text-muted-foreground">
              <span>
                Chỉ đọc (D-008) · Mọi số liệu đều xác thực từ công cụ AML
              </span>
              <span>Enter gửi · Shift+Enter xuống dòng</span>
            </div>
          </form>
        </aside>
      )}
    </>
  )
}
