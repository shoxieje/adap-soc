import { Link } from "@tanstack/react-router"
import { ArrowUpRight } from "lucide-react"

import type {
  ChatGlossaryBlock,
  ChatKpiBlock,
  ChatLegalBlock,
  ChatResponse,
  ChatRuleBlock,
  ChatSeriesBlock,
  ChatTableBlock,
} from "@/client"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { cn } from "@/lib/utils"
import {
  type CellFormat,
  formatCellValue,
  type InlineNode,
  parseInlineNodes,
  parseMarkdownBlocks,
  RULE_CATEGORY_LABEL,
  RULE_PARAM_LABEL,
  RULE_ROLE_LABEL,
} from "./copilotState"

export type ChatBlock = NonNullable<ChatResponse["blocks"]>[number]

function InlineNodes({ nodes }: { nodes: InlineNode[] }) {
  return (
    <>
      {nodes.map((node, i) => {
        const key = `${node.kind}-${i}`
        if (node.kind === "bold") {
          return (
            <strong key={key} className="font-semibold text-foreground">
              <InlineNodes nodes={node.children} />
            </strong>
          )
        }
        if (node.kind === "italic") {
          return (
            <em key={key} className="text-muted-foreground italic">
              <InlineNodes nodes={node.children} />
            </em>
          )
        }
        if (node.kind === "code") {
          return (
            <code
              key={key}
              className="rounded-md bg-muted px-1.5 py-0.5 font-mono text-[12px] text-foreground"
            >
              {node.value}
            </code>
          )
        }
        return <span key={key}>{node.value}</span>
      })}
    </>
  )
}

export function SafeMarkdown({ content }: { content: string }) {
  const blocks = parseMarkdownBlocks(content)
  return (
    <div className="flex flex-col gap-2.5 text-[15px] leading-relaxed text-foreground">
      {blocks.map((block, idx) => {
        const key = `${block.kind}-${idx}`
        if (block.kind === "heading") {
          return (
            <h4
              key={key}
              className={cn(
                "mt-1 font-medium tracking-tight text-foreground",
                block.level === 1
                  ? "text-base"
                  : block.level === 2
                    ? "text-[15.5px]"
                    : "text-[15px]",
              )}
            >
              <InlineNodes nodes={parseInlineNodes(block.text)} />
            </h4>
          )
        }
        if (block.kind === "list") {
          const Tag = block.ordered ? "ol" : "ul"
          return (
            <Tag
              key={key}
              className={cn(
                "space-y-1 pl-4",
                block.ordered ? "list-decimal" : "list-disc",
              )}
            >
              {block.items.map((item, j) => (
                <li
                  key={`${key}-${j}`}
                  style={
                    item.level > 0
                      ? { marginLeft: `${item.level * 16}px` }
                      : undefined
                  }
                  className="marker:text-muted-foreground"
                >
                  <InlineNodes nodes={parseInlineNodes(item.text)} />
                </li>
              ))}
            </Tag>
          )
        }
        return (
          <p key={key}>
            <InlineNodes nodes={parseInlineNodes(block.text)} />
          </p>
        )
      })}
    </div>
  )
}

function KpiBlockCard({ block }: { block: ChatKpiBlock }) {
  return (
    <section className="overflow-hidden rounded-md border bg-card">
      <div className="border-b bg-muted/35 px-4 py-2 text-xs font-medium text-muted-foreground">
        {block.title}
      </div>
      <div className="grid grid-cols-2 gap-px bg-border sm:grid-cols-3 lg:grid-cols-4">
        {block.items.map((item) => (
          <div
            key={item.label}
            className="flex flex-col justify-between gap-1 bg-card px-4 py-3"
          >
            <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
              {item.tone && item.tone !== "neutral" && (
                <span
                  aria-hidden
                  className="size-2 shrink-0 rounded-full"
                  style={{ background: `var(--outcome-${item.tone})` }}
                />
              )}
              <span className="truncate">{item.label}</span>
            </div>
            <div className="flex flex-wrap items-baseline gap-2">
              <span className="text-lg font-semibold tabular-nums text-foreground">
                {formatCellValue(
                  item.value,
                  (item.format ?? "text") as CellFormat,
                )}
              </span>
              {item.delta_pct !== null && item.delta_pct !== undefined && (
                <span className="text-xs tabular-nums text-muted-foreground">
                  {item.delta_pct > 0 ? "+" : ""}
                  {formatCellValue(item.delta_pct, "pct")}
                </span>
              )}
            </div>
            {item.note && (
              <div className="text-[11px] text-muted-foreground">
                {item.note}
              </div>
            )}
          </div>
        ))}
      </div>
    </section>
  )
}

const shortDay = (iso: string) =>
  /^\d{4}-\d{2}-\d{2}$/.test(iso)
    ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}`
    : iso

function SeriesBlockCard({ block }: { block: ChatSeriesBlock }) {
  const fmt = (block.metric_format ?? "int") as CellFormat
  const hasGroups = block.points.some((p) => Boolean(p.group))
  const maxVal = Math.max(
    ...block.points.map((p) => p.value),
    block.threshold ?? 0,
    1e-6,
  )

  if (hasGroups) {
    return (
      <section className="overflow-hidden rounded-md border bg-card">
        <div className="flex items-baseline justify-between gap-2 border-b bg-muted/35 px-4 py-2">
          <span className="text-xs font-medium text-muted-foreground">
            {block.title}
          </span>
          {block.threshold !== null && block.threshold !== undefined && (
            <span className="text-[11px] tabular-nums text-muted-foreground">
              Ngưỡng {formatCellValue(block.threshold, fmt)}
            </span>
          )}
        </div>
        <div className="flex flex-col gap-2 p-4">
          {block.points.slice(0, 16).map((p, idx) => {
            const pct = Math.max(2, Math.min(100, (p.value / maxVal) * 100))
            return (
              <div
                key={`${p.label}-${p.group ?? idx}`}
                className="grid grid-cols-[9rem_1fr_auto] items-center gap-3 text-xs"
              >
                <span className="truncate font-mono text-[11px] text-muted-foreground">
                  {shortDay(p.label)} · {p.group}
                </span>
                <div className="h-2 overflow-hidden rounded-md bg-muted">
                  <div
                    className={cn(
                      "h-full",
                      p.flagged ? "bg-foreground" : "bg-foreground/40",
                    )}
                    style={{ width: `${pct}%` }}
                  />
                </div>
                <span className="font-medium tabular-nums">
                  {formatCellValue(p.value, fmt)}
                </span>
              </div>
            )
          })}
        </div>
      </section>
    )
  }

  const W = 720
  const H = 176
  const pad = { top: 18, right: 16, bottom: 26, left: 56 }
  const cw = W - pad.left - pad.right
  const ch = H - pad.top - pad.bottom
  const n = block.points.length
  const slot = cw / Math.max(n, 1)
  const barW = Math.min(44, Math.max(8, slot * 0.56))
  const y = (v: number) => pad.top + ch - (v / maxVal) * ch
  const tickIndices =
    n <= 8
      ? block.points.map((_, i) => i)
      : [0, Math.floor((n - 1) / 3), Math.floor(((n - 1) * 2) / 3), n - 1]

  return (
    <section className="overflow-hidden rounded-md border bg-card">
      <div className="flex items-baseline justify-between gap-2 border-b bg-muted/35 px-4 py-2">
        <span className="text-xs font-medium text-muted-foreground">
          {block.title}
        </span>
        <span className="text-[11px] tabular-nums text-muted-foreground">
          {block.metric_label}
          {block.threshold !== null && block.threshold !== undefined
            ? ` · Ngưỡng ${formatCellValue(block.threshold, fmt)}`
            : ""}
        </span>
      </div>
      <div className="p-4">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          width="100%"
          className="block h-auto w-full text-foreground"
          role="img"
        >
          <title>{block.title}</title>
          {[0, 0.5, 1].map((t) => {
            const py = pad.top + ch * (1 - t)
            return (
              <g key={t}>
                <line
                  x1={pad.left}
                  x2={W - pad.right}
                  y1={py}
                  y2={py}
                  stroke="currentColor"
                  strokeOpacity="0.1"
                />
                <text
                  x={pad.left - 8}
                  y={py + 3}
                  textAnchor="end"
                  className="fill-muted-foreground text-[11px] tabular-nums"
                >
                  {formatCellValue(maxVal * t, fmt)}
                </text>
              </g>
            )
          })}
          {block.threshold !== null && block.threshold !== undefined && (
            <line
              x1={pad.left}
              x2={W - pad.right}
              y1={y(block.threshold)}
              y2={y(block.threshold)}
              stroke="currentColor"
              strokeOpacity="0.45"
              strokeDasharray="4 4"
            />
          )}
          {block.points.map((p, idx) => {
            const cx = pad.left + slot * idx + slot / 2
            const barTop = y(p.value)
            const barH = Math.max(2, pad.top + ch - barTop)
            return (
              <g key={`${p.label}-${idx}`}>
                <rect
                  x={cx - barW / 2}
                  y={barTop}
                  width={barW}
                  height={barH}
                  rx={2}
                  fill="currentColor"
                  fillOpacity={p.flagged ? 0.9 : 0.35}
                >
                  <title>{`${p.label}: ${formatCellValue(p.value, fmt)}`}</title>
                </rect>
                {n <= 10 && (
                  <text
                    x={cx}
                    y={Math.max(pad.top + 10, barTop - 5)}
                    textAnchor="middle"
                    className="fill-foreground text-[10px] font-medium tabular-nums"
                  >
                    {formatCellValue(p.value, fmt)}
                  </text>
                )}
              </g>
            )
          })}
          {tickIndices.map((idx) => {
            const p = block.points[idx]
            if (!p) return null
            const cx = pad.left + slot * idx + slot / 2
            return (
              <text
                key={p.label}
                x={cx}
                y={H - 6}
                textAnchor="middle"
                className="fill-muted-foreground text-[11px] tabular-nums"
              >
                {shortDay(p.label)}
              </text>
            )
          })}
        </svg>
      </div>
    </section>
  )
}

function TableBlockCard({ block }: { block: ChatTableBlock }) {
  return (
    <section className="overflow-hidden rounded-md border bg-card">
      <div className="flex items-center justify-between gap-2 border-b bg-muted/35 px-4 py-2 text-xs">
        <span className="font-medium text-muted-foreground">{block.title}</span>
        <span className="tabular-nums text-muted-foreground">
          {block.rows.length.toLocaleString("vi-VN")} dòng
        </span>
      </div>
      <div className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow className="bg-muted/30 hover:bg-muted/30">
              {block.columns.map((col) => (
                <TableHead
                  key={col.key}
                  className={cn(
                    "h-8 px-3 text-xs font-medium whitespace-nowrap text-muted-foreground",
                    col.align === "right" && "text-right",
                  )}
                >
                  {col.label}
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {block.rows.map((row, rowIdx) => (
              <TableRow key={rowIdx} className="hover:bg-muted/35">
                {block.columns.map((col) => {
                  const raw = row[col.key]
                  const fmt = (col.format ?? "text") as CellFormat
                  const formatted = formatCellValue(raw, fmt)
                  const isRuleLink =
                    col.key === "rule_id" &&
                    typeof raw === "string" &&
                    /^[A-Za-z0-9_]+$/.test(raw)
                  const showShareBar =
                    fmt === "pct" &&
                    (col.key.includes("share") || col.key.includes("rate")) &&
                    typeof raw === "number" &&
                    raw >= 0 &&
                    raw <= 100

                  return (
                    <TableCell
                      key={col.key}
                      className={cn(
                        "h-8 px-3 py-1.5 text-xs",
                        col.align === "right" && "text-right tabular-nums",
                        col.format === "code" && "font-mono",
                      )}
                    >
                      {isRuleLink ? (
                        <Link
                          to="/rules"
                          hash={raw}
                          className="font-mono font-medium underline underline-offset-4 hover:text-muted-foreground"
                        >
                          {formatted}
                        </Link>
                      ) : showShareBar ? (
                        <span className="inline-flex items-center justify-end gap-2">
                          <span
                            aria-hidden
                            className="hidden h-1.5 w-10 overflow-hidden rounded-sm bg-muted sm:inline-block"
                          >
                            <span
                              className="block h-full bg-foreground/70"
                              style={{ width: `${Math.max(2, raw)}%` }}
                            />
                          </span>
                          <span>{formatted}</span>
                        </span>
                      ) : (
                        formatted
                      )}
                    </TableCell>
                  )
                })}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </section>
  )
}

function RuleBlockCard({ block }: { block: ChatRuleBlock }) {
  return (
    <section className="flex flex-col gap-3 rounded-md border bg-card p-4 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b pb-2.5">
        <div className="flex flex-wrap items-baseline gap-2.5">
          <Link
            to="/rules"
            hash={block.rule_id}
            className="font-mono text-sm font-semibold underline underline-offset-4 hover:text-muted-foreground"
          >
            {block.rule_id}
          </Link>
          <span className="font-medium text-foreground">{block.name_vi}</span>
        </div>
        <span className="text-xs text-muted-foreground">
          {RULE_CATEGORY_LABEL[block.category] ?? block.category} ·{" "}
          {RULE_ROLE_LABEL[block.role] ?? block.role}
        </span>
      </div>
      <p className="text-sm leading-relaxed text-foreground">
        {block.exact_logic}
      </p>
      {block.parameters && block.parameters.length > 0 && (
        <dl className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-6 gap-y-1.5 rounded-md border bg-muted/25 px-3 py-2.5 text-xs">
          {block.parameters.map((kv) => {
            const label = RULE_PARAM_LABEL[kv.key]
            return (
              <div key={kv.key} className="contents">
                <dt
                  className={cn("text-muted-foreground", !label && "font-mono")}
                  title={label ? kv.key : undefined}
                >
                  {label ?? kv.key}
                </dt>
                <dd className="text-right font-mono font-medium tabular-nums text-foreground">
                  {kv.value}
                </dd>
              </div>
            )
          })}
        </dl>
      )}
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs text-muted-foreground">
        <span>{block.reviewer_guidance}</span>
        <span className="font-medium text-foreground">
          Không tự khoá tài khoản
        </span>
      </div>
      {block.references && block.references.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t pt-2 text-xs">
          <span className="text-muted-foreground">Tài liệu tham chiếu:</span>
          {block.references.map((ref) => {
            let host = ""
            try {
              host = new URL(ref.url).hostname
            } catch {
              host = ""
            }
            return (
              <a
                key={ref.url}
                href={ref.url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 underline underline-offset-4 hover:text-muted-foreground"
              >
                <span>
                  {ref.title}
                  {host ? ` (${host})` : ""}
                </span>
                <ArrowUpRight className="size-3" />
              </a>
            )
          })}
        </div>
      )}
    </section>
  )
}

function LegalBlockCard({
  block,
  onAsk,
}: {
  block: ChatLegalBlock
  onAsk: (q: string) => void
}) {
  return (
    <section className="flex flex-col gap-3">
      {block.entries.map((entry) => {
        let host: string | null = null
        if (entry.url) {
          try {
            host = new URL(entry.url).hostname
          } catch {
            host = null
          }
        }
        return (
          <article
            key={entry.ref}
            className="flex flex-col gap-2.5 rounded-md border bg-card p-4 text-sm"
          >
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b pb-2.5">
              <div className="flex flex-col gap-0.5">
                <h4 className="font-semibold text-foreground">
                  {entry.heading}
                </h4>
                {entry.document_title && (
                  <span className="text-xs text-muted-foreground">
                    {entry.document_title}
                  </span>
                )}
              </div>
              <span className="font-mono text-xs tabular-nums text-muted-foreground">
                {entry.doc_number} · hiệu lực {entry.effective_from}
              </span>
            </div>
            <p className="max-w-prose text-[13.5px] leading-relaxed whitespace-pre-wrap text-foreground">
              {entry.text}
            </p>
            <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-2 text-xs text-muted-foreground">
              <span className="font-mono">{entry.ref}</span>
              {entry.url && (
                <a
                  href={entry.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 underline underline-offset-4 hover:text-foreground"
                >
                  <span>Văn bản gốc{host ? ` (${host})` : ""}</span>
                  <ArrowUpRight className="size-3.5" />
                </a>
              )}
            </div>
            {entry.parts && entry.parts.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                <span className="text-xs text-muted-foreground">
                  Khoản / điểm:
                </span>
                {entry.parts.map((part) => (
                  <button
                    key={part}
                    type="button"
                    onClick={() => onAsk(part)}
                    className="rounded-md border bg-muted/30 px-2 py-0.5 font-mono text-[11px] text-foreground transition-colors hover:bg-muted"
                  >
                    {part.split("/").pop()}
                  </button>
                ))}
              </div>
            )}
          </article>
        )
      })}
    </section>
  )
}

function GlossaryBlockCard({
  block,
  onAsk,
}: {
  block: ChatGlossaryBlock
  onAsk: (q: string) => void
}) {
  return (
    <section className="flex flex-col gap-2.5 rounded-md border bg-card p-4 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b pb-2.5">
        <h4 className="font-semibold text-foreground">{block.term_vi}</h4>
        {block.term_en && (
          <span className="text-xs text-muted-foreground">{block.term_en}</span>
        )}
      </div>
      <p className="max-w-prose leading-relaxed text-foreground">
        {block.definition_vi}
      </p>
      {block.relevance_in_system && (
        <p className="text-xs text-muted-foreground">
          <span className="font-medium text-foreground">Trong hệ thống: </span>
          {block.relevance_in_system}
        </p>
      )}
      {block.related_rule_ids && block.related_rule_ids.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-muted-foreground">Quy chuẩn liên quan:</span>
          {block.related_rule_ids.map((rid) => (
            <button
              key={rid}
              type="button"
              onClick={() => onAsk(`Giải thích quy chuẩn ${rid}`)}
              className="rounded-md border bg-muted/30 px-2 py-0.5 font-mono text-[11px] text-foreground transition-colors hover:bg-muted"
            >
              {rid}
            </button>
          ))}
        </div>
      )}
      {block.legal_refs && block.legal_refs.length > 0 && (
        <div className="flex flex-col gap-1 border-t pt-2 text-xs">
          {block.legal_refs.map((ref, idx) => (
            <div
              key={`${ref.doc_number}-${ref.article}-${idx}`}
              className="flex flex-wrap items-center justify-between gap-2"
            >
              <span className="text-muted-foreground">
                <span className="font-medium text-foreground">
                  {ref.doc_number}
                </span>
                {ref.article ? ` · ${ref.article}` : ""}
                {ref.effective_from ? ` (hiệu lực ${ref.effective_from})` : ""}
              </span>
              <div className="flex items-center gap-3">
                {ref.article_ref && (
                  <button
                    type="button"
                    onClick={() => onAsk(ref.article_ref as string)}
                    className="font-mono text-[11px] underline underline-offset-4 hover:text-foreground"
                  >
                    Đọc {ref.article_ref}
                  </button>
                )}
                {ref.url && (
                  <a
                    href={ref.url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-muted-foreground underline underline-offset-4 hover:text-foreground"
                  >
                    Nguồn <ArrowUpRight className="size-3" />
                  </a>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
      {block.external_refs && block.external_refs.length > 0 && (
        <div className="flex flex-col gap-1 border-t pt-2 text-xs">
          <div className="text-[11px] font-medium text-muted-foreground">
            Tài liệu tham chiếu
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            {block.external_refs.map((ref) => (
              <a
                key={ref.url}
                href={ref.url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-muted-foreground underline underline-offset-4 hover:text-foreground"
              >
                {ref.title}
                <ArrowUpRight className="size-3" />
              </a>
            ))}
          </div>
        </div>
      )}
    </section>
  )
}

export function ChatBlockView({
  block,
  onAsk,
}: {
  block: ChatBlock
  onAsk: (q: string) => void
}) {
  if (block.kind === "kpi") return <KpiBlockCard block={block} />
  if (block.kind === "table") return <TableBlockCard block={block} />
  if (block.kind === "series") return <SeriesBlockCard block={block} />
  if (block.kind === "rule") return <RuleBlockCard block={block} />
  if (block.kind === "legal")
    return <LegalBlockCard block={block} onAsk={onAsk} />
  return <GlossaryBlockCard block={block} onAsk={onAsk} />
}
