import { ArrowUpRight } from "lucide-react"
import { useId } from "react"

import type {
  ChatGlossaryBlock,
  ChatKpiBlock,
  ChatLegalBlock,
  ChatResponse,
  ChatRuleBlock,
  ChatSeriesBlock,
  ChatTableBlock,
} from "@/client"
import { LegalRef, RefText } from "@/components/References/RefText"
import {
  humanizeLegalRef,
  type References,
} from "@/components/References/references"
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
  buildLegalQuery,
  type CellFormat,
  formatCellValue,
  formatIsoDay,
  percentBarValue,
  RULE_CATEGORY_LABEL,
  RULE_PARAM_LABEL,
  RULE_ROLE_LABEL,
  sanitizeMarkdownHref,
} from "./copilotState"

type ChatBlock = NonNullable<ChatResponse["blocks"]>[number]
type BlockProps<T> = {
  block: T
  refs: References
}

function safeExternalUrl(raw: string | null | undefined): {
  href: string
  host: string
} | null {
  const safe = sanitizeMarkdownHref(raw)
  if (!safe?.external) return null
  try {
    return { href: safe.href, host: new URL(safe.href).hostname }
  } catch {
    return { href: safe.href, host: "" }
  }
}

function KpiBlockCard({ block, refs }: BlockProps<ChatKpiBlock>) {
  const cols =
    block.items.length <= 2
      ? "grid-cols-2"
      : block.items.length === 3 ||
          block.items.length === 5 ||
          block.items.length === 6
        ? "grid-cols-2 sm:grid-cols-3"
        : "grid-cols-2 sm:grid-cols-4"

  return (
    <section className="overflow-hidden rounded-md border bg-card">
      <h3 className="border-b bg-muted/35 px-4 py-2 text-xs font-medium text-muted-foreground">
        <RefText text={block.title} refs={refs} />
      </h3>
      <div className={cn("grid -mr-px -mb-px bg-card", cols)}>
        {block.items.map((item) => (
          <div
            key={item.label}
            className="flex flex-col justify-start gap-1 border-r border-b bg-card px-4 py-3"
          >
            <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
              {item.tone && item.tone !== "neutral" && (
                <span
                  aria-hidden="true"
                  className="size-2 shrink-0 rounded-full"
                  style={{ background: `var(--outcome-${item.tone})` }}
                />
              )}
              <span className="truncate">
                <RefText text={item.label} refs={refs} />
              </span>
            </div>
            <div className="flex flex-wrap items-baseline gap-2">
              <span className="text-base font-semibold tabular-nums text-foreground">
                <RefText
                  text={formatCellValue(
                    item.value,
                    (item.format ?? "text") as CellFormat,
                  )}
                  refs={refs}
                />
              </span>
              {item.delta_pct !== null && item.delta_pct !== undefined && (
                <span className="text-xs tabular-nums text-muted-foreground">
                  {item.delta_pct > 0 ? "+" : ""}
                  {formatCellValue(item.delta_pct, "pct")}
                </span>
              )}
            </div>
            {item.note && (
              <div className="text-xs text-muted-foreground">
                <RefText text={item.note} refs={refs} />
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

function SeriesBlockCard({ block, refs }: BlockProps<ChatSeriesBlock>) {
  const fmt = (block.metric_format ?? "int") as CellFormat

  if (block.points.length === 0) {
    return (
      <section className="overflow-hidden rounded-md border bg-card">
        <h3 className="border-b bg-muted/35 px-4 py-2 text-xs font-medium text-muted-foreground">
          <RefText text={block.title} refs={refs} />
        </h3>
        <p className="px-4 py-4 text-xs text-muted-foreground">
          Không có điểm dữ liệu.
        </p>
      </section>
    )
  }

  const hasGroups = block.points.some((p) => Boolean(p.group))
  const maxVal = block.points.reduce(
    (max, point) => Math.max(max, point.value),
    Math.max(block.threshold ?? 0, 1e-6),
  )

  if (hasGroups) {
    return (
      <section className="overflow-hidden rounded-md border bg-card">
        <div className="flex flex-wrap items-baseline justify-between gap-2 border-b bg-muted/35 px-4 py-2">
          <h3 className="text-xs font-medium text-muted-foreground">
            <RefText text={block.title} refs={refs} />
          </h3>
          {block.threshold !== null && block.threshold !== undefined && (
            <span className="text-xs tabular-nums text-muted-foreground">
              Ngưỡng {formatCellValue(block.threshold, fmt)}
            </span>
          )}
        </div>
        <div className="flex flex-col gap-2 p-4">
          {block.points.map((p, idx) => {
            const pct = Math.max(
              2,
              Math.min(100, (Math.max(0, p.value) / maxVal) * 100),
            )
            return (
              <div
                key={`${p.label}-${p.group ?? ""}-${idx}`}
                className="grid grid-cols-[minmax(0,7.5rem)_1fr_auto] items-center gap-3 text-xs sm:grid-cols-[10rem_1fr_auto]"
              >
                <span className="break-words tabular-nums text-muted-foreground">
                  <RefText
                    text={[shortDay(p.label), p.group]
                      .filter(Boolean)
                      .join(" · ")}
                    refs={refs}
                  />
                </span>
                <div className="h-2 overflow-hidden rounded-sm bg-muted">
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
  const H = 188
  const pad = { top: 26, right: 16, bottom: 26, left: 56 }
  const cw = W - pad.left - pad.right
  const ch = H - pad.top - pad.bottom
  const n = block.points.length
  const slot = cw / Math.max(n, 1)
  const barW = Math.min(44, slot * 0.72)
  const y = (v: number) => pad.top + ch - (Math.max(0, v) / maxVal) * ch
  const tickIndices =
    n <= 8
      ? block.points.map((_, i) => i)
      : Array.from(
          new Set([
            0,
            Math.floor((n - 1) / 3),
            Math.floor(((n - 1) * 2) / 3),
            n - 1,
          ]),
        )

  return (
    <section className="overflow-hidden rounded-md border bg-card">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b bg-muted/35 px-4 py-2">
        <h3 className="text-xs font-medium text-muted-foreground">
          <RefText text={block.title} refs={refs} />
        </h3>
        <span className="text-xs tabular-nums text-muted-foreground">
          <RefText text={block.metric_label} refs={refs} />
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
          aria-label={block.title}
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
                  <title>{`${formatIsoDay(p.label)}: ${formatCellValue(p.value, fmt)}`}</title>
                </rect>
                {n <= 10 && (
                  <text
                    x={cx}
                    y={barTop - 7}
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
                key={`${p.label}-${idx}`}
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

function TableBlockCard({ block, refs }: BlockProps<ChatTableBlock>) {
  const headingId = useId()

  return (
    <section
      aria-labelledby={headingId}
      className="overflow-hidden rounded-md border bg-card"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b bg-muted/35 px-4 py-2 text-xs">
        <div className="flex flex-col gap-0.5">
          <h3 id={headingId} className="font-medium text-muted-foreground">
            <RefText text={block.title} refs={refs} />
          </h3>
          {block.subtitle && (
            <span className="text-xs text-muted-foreground/80">
              <RefText text={block.subtitle} refs={refs} />
            </span>
          )}
        </div>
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
                  scope="col"
                  className={cn(
                    "h-8 px-3 text-xs font-medium whitespace-nowrap text-muted-foreground",
                    col.align === "right" && "text-right",
                  )}
                >
                  <RefText text={col.label} refs={refs} />
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {block.rows.length === 0 ? (
              <TableRow>
                <TableCell
                  colSpan={Math.max(1, block.columns.length)}
                  className="px-3 py-4 text-center text-xs text-muted-foreground"
                >
                  Không có dữ liệu.
                </TableCell>
              </TableRow>
            ) : (
              block.rows.map((row, rowIdx) => (
                <TableRow key={rowIdx} className="hover:bg-muted/35">
                  {block.columns.map((col) => {
                    const raw = row[col.key]
                    const fmt = (col.format ?? "text") as CellFormat
                    const formatted = formatCellValue(raw, fmt)
                    const percent = percentBarValue(raw, fmt)

                    return (
                      <TableCell
                        key={col.key}
                        className={cn(
                          "px-3 py-2 text-xs align-top",
                          col.align === "right" &&
                            "text-right whitespace-nowrap tabular-nums",
                          col.format === "code" &&
                            "font-mono whitespace-nowrap",
                          col.align !== "right" &&
                            col.format !== "code" &&
                            "max-w-[260px] break-words whitespace-normal",
                        )}
                      >
                        {percent !== null ? (
                          <span className="inline-flex items-center justify-end gap-2">
                            <span
                              aria-hidden="true"
                              className="hidden h-1.5 w-10 overflow-hidden rounded-sm bg-muted sm:inline-block"
                            >
                              <span
                                className="block h-full bg-foreground/70"
                                style={{ width: `${percent}%` }}
                              />
                            </span>
                            <span>{formatted}</span>
                          </span>
                        ) : fmt === "text" || fmt === "code" ? (
                          <RefText text={formatted} refs={refs} />
                        ) : (
                          formatted
                        )}
                      </TableCell>
                    )
                  })}
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </div>
    </section>
  )
}

function RuleBlockCard({ block, refs }: BlockProps<ChatRuleBlock>) {
  const safeRefs = (block.references ?? [])
    .map((ref) => {
      const checked = safeExternalUrl(ref.url)
      return checked ? { ...ref, ...checked } : null
    })
    .filter((ref): ref is NonNullable<typeof ref> => ref !== null)

  return (
    <section className="flex flex-col gap-3 rounded-md border bg-card p-4 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b pb-2.5">
        <div className="flex flex-wrap items-baseline gap-2.5">
          <RefText text={block.rule_id} refs={refs} />
          <h3 className="font-medium text-foreground">
            <RefText text={block.name_vi} refs={refs} />
          </h3>
        </div>
        <span className="text-xs text-muted-foreground">
          {RULE_CATEGORY_LABEL[block.category] ?? block.category} ·{" "}
          {RULE_ROLE_LABEL[block.role] ?? block.role}
        </span>
      </div>
      <p className="text-sm leading-relaxed break-words text-foreground">
        <RefText text={block.exact_logic} refs={refs} />
      </p>
      {block.parameters && block.parameters.length > 0 && (
        <dl className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-6 gap-y-1.5 rounded-md border bg-muted/25 px-3 py-2.5 text-xs">
          {block.parameters.map((kv) => {
            const label = RULE_PARAM_LABEL[kv.key]
            return (
              <div key={kv.key} className="contents">
                <dt
                  className={cn("text-muted-foreground", !label && "font-mono")}
                >
                  {label ?? kv.key}
                </dt>
                <dd className="text-right font-mono font-medium tabular-nums text-foreground">
                  <RefText text={kv.value} refs={refs} />
                </dd>
              </div>
            )
          })}
        </dl>
      )}
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs text-muted-foreground">
        <span>
          <RefText text={block.reviewer_guidance} refs={refs} />
        </span>
        <span className="font-medium text-foreground">
          Không tự khoá tài khoản
        </span>
      </div>
      {safeRefs.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t pt-2 text-xs">
          <span className="text-muted-foreground">Tài liệu tham chiếu:</span>
          {safeRefs.map((ref) => (
            <a
              key={ref.href}
              href={ref.href}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 underline underline-offset-4 hover:text-muted-foreground"
            >
              <span>
                {ref.title}
                {ref.host ? ` (${ref.host})` : ""}
              </span>
              <ArrowUpRight aria-hidden="true" className="size-3" />
            </a>
          ))}
        </div>
      )}
    </section>
  )
}

function LegalBlockCard({
  block,
  refs,
  onAsk,
}: BlockProps<ChatLegalBlock> & {
  onAsk: (q: string) => void
}) {
  return (
    <section className="flex flex-col gap-3">
      {block.entries.length > 1 && block.title && (
        <h3 className="text-xs font-medium text-muted-foreground">
          <RefText text={block.title} refs={refs} />
        </h3>
      )}
      {block.entries.map((entry) => {
        const legal = refs.citedLegal?.get(entry.ref.toLowerCase())
        return (
          <article
            key={entry.ref}
            className="flex flex-col gap-2.5 rounded-md border bg-card p-4 text-sm"
          >
            <div className="flex flex-wrap items-baseline justify-between gap-2 border-b pb-2.5">
              <div className="flex flex-col gap-0.5">
                <h3 className="font-medium text-foreground">
                  {legal ? (
                    <LegalRef
                      legal={legal}
                      label={humanizeLegalRef(entry.heading)}
                      sourceLabel="bản gốc"
                    />
                  ) : (
                    <RefText
                      text={humanizeLegalRef(entry.heading)}
                      refs={refs}
                    />
                  )}
                </h3>
                {entry.document_title && (
                  <span className="text-xs text-muted-foreground">
                    <RefText text={entry.document_title} refs={refs} />
                  </span>
                )}
              </div>
              <span className="text-xs tabular-nums text-muted-foreground">
                {humanizeLegalRef(entry.doc_number)} · hiệu lực{" "}
                {formatIsoDay(entry.effective_from)}
              </span>
            </div>
            <p className="max-w-prose text-sm leading-relaxed break-words whitespace-pre-wrap text-foreground">
              <RefText text={entry.text} refs={refs} />
            </p>
            {entry.parts && entry.parts.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                <span className="text-xs text-muted-foreground">
                  Khoản / điểm:
                </span>
                {entry.parts.map((part) => {
                  const legal = refs.citedLegal?.get(part.toLowerCase())
                  return legal ? (
                    <span key={part} className="text-xs">
                      <LegalRef legal={legal} />
                    </span>
                  ) : (
                    <button
                      key={part}
                      type="button"
                      onClick={() => onAsk(buildLegalQuery(part))}
                      className="rounded-md border bg-muted/30 px-2 py-0.5 text-xs text-foreground transition-colors hover:bg-muted"
                    >
                      {humanizeLegalRef(part)}
                    </button>
                  )
                })}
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
  refs,
  onAsk,
}: BlockProps<ChatGlossaryBlock> & {
  onAsk: (q: string) => void
}) {
  const safeExternalRefs = (block.external_refs ?? [])
    .map((ref) => {
      const checked = safeExternalUrl(ref.url)
      return checked ? { ...ref, ...checked } : null
    })
    .filter((ref): ref is NonNullable<typeof ref> => ref !== null)

  return (
    <section className="flex flex-col gap-2.5 rounded-md border bg-card p-4 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b pb-2.5">
        <h3 className="font-medium text-foreground">
          <RefText text={block.term_vi} refs={refs} />
        </h3>
        {block.term_en && (
          <span className="text-xs text-muted-foreground">
            <RefText text={block.term_en} refs={refs} />
          </span>
        )}
      </div>
      <p className="max-w-prose leading-relaxed break-words text-foreground">
        <RefText text={block.definition_vi} refs={refs} />
      </p>
      {block.relevance_in_system && (
        <p className="text-xs leading-relaxed text-muted-foreground">
          <span className="font-medium text-foreground">Trong hệ thống: </span>
          <RefText text={block.relevance_in_system} refs={refs} />
        </p>
      )}
      {block.related_rule_ids && block.related_rule_ids.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-muted-foreground">Quy chuẩn liên quan:</span>
          {block.related_rule_ids.map((rid) => (
            <RefText key={rid} text={rid} refs={refs} />
          ))}
        </div>
      )}
      {block.legal_refs && block.legal_refs.length > 0 && (
        <div className="flex flex-col gap-1 border-t pt-2 text-xs">
          {block.legal_refs.map((ref) => {
            const id = ref.article_ref
            const legal = id
              ? refs.citedLegal?.get(id.toLowerCase())
              : undefined
            const label = id
              ? humanizeLegalRef(id)
              : [ref.doc_number, ref.article].filter(Boolean).join(" · ")
            return (
              <div
                key={id ?? label}
                className="flex flex-wrap items-center justify-between gap-2"
              >
                <span className="text-muted-foreground">
                  {legal ? (
                    <LegalRef
                      legal={legal}
                      label={label}
                      sourceLabel="bản gốc"
                    />
                  ) : (
                    label
                  )}
                  {ref.effective_from
                    ? ` (hiệu lực ${formatIsoDay(ref.effective_from)})`
                    : ""}
                </span>
                {id && (
                  <button
                    type="button"
                    onClick={() => onAsk(buildLegalQuery(id))}
                    className="text-xs underline underline-offset-4 hover:text-foreground"
                  >
                    Hỏi Trợ lý
                  </button>
                )}
              </div>
            )
          })}
        </div>
      )}
      {safeExternalRefs.length > 0 && (
        <div className="flex flex-col gap-1 border-t pt-2 text-xs">
          <div className="font-medium text-muted-foreground">
            Tài liệu tham chiếu
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            {safeExternalRefs.map((ref) => (
              <a
                key={ref.href}
                href={ref.href}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-muted-foreground underline underline-offset-4 hover:text-foreground"
              >
                {ref.title}
                <ArrowUpRight aria-hidden="true" className="size-3" />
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
  refs,
  onAsk,
}: BlockProps<ChatBlock> & {
  onAsk: (q: string) => void
}) {
  if (block.kind === "kpi") return <KpiBlockCard block={block} refs={refs} />
  if (block.kind === "table")
    return <TableBlockCard block={block} refs={refs} />
  if (block.kind === "series")
    return <SeriesBlockCard block={block} refs={refs} />
  if (block.kind === "rule") return <RuleBlockCard block={block} refs={refs} />
  if (block.kind === "legal")
    return <LegalBlockCard block={block} refs={refs} onAsk={onAsk} />
  return <GlossaryBlockCard block={block} refs={refs} onAsk={onAsk} />
}
