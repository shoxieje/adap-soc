import { keepPreviousData, useQuery } from "@tanstack/react-query"
import {
  ArrowDown,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  Columns3,
  X,
} from "lucide-react"
import { type ReactNode, useEffect, useMemo, useState } from "react"

import {
  type Facet,
  type Sort,
  TableToolbar,
} from "@/components/Common/TableToolbar"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Sheet,
  SheetClose,
  SheetContent,
  SheetTitle,
} from "@/components/ui/sheet"
import { Skeleton } from "@/components/ui/skeleton"
import { type LocalQuery, queryRows } from "@/hooks/useTableQuery"
import { useI18n } from "@/lib/i18n"
import { cn } from "@/lib/utils"

// One table for every staff list (traces, accounts, transactions, cases, people), shaped like
// an observability console: the shared toolbar (search, filters with counts, sort), a column
// chooser, sortable columns, pages, and a row that opens a side panel.

/** The staff list endpoints reject a longer `q` (MAX_SEARCH_LENGTH in the API). */
const MAX_SEARCH_LENGTH = 120
export interface Column<T> {
  id: string
  label: string
  cell: (row: T) => ReactNode
  /** Sort by this column (the source decides how). */
  sortable?: boolean
  align?: "left" | "right"
  /** Off until the reader turns it on in Cột. */
  hidden?: boolean
  className?: string
}

export interface ViewState {
  q: string
  filters: Record<string, string[]>
  sort: Sort | null
  page: number // from 0
  size: number
}

export interface ViewPage<T> {
  rows: T[]
  total: number
  facets: Facet[]
}

export type Source<T> = (state: ViewState) => Promise<ViewPage<T>>

const SIZES = [25, 50, 100]
const SKELETON_ROWS = [0, 1, 2, 3, 4, 5]
const LEFT_SKEL_WIDTHS = ["w-28", "w-36", "w-24", "w-32", "w-20", "w-28"]
const RIGHT_SKEL_WIDTHS = ["w-14", "w-16", "w-12", "w-16", "w-14", "w-12"]

export function StaffTable<T>({
  id,
  title,
  columns,
  source,
  rowId,
  detail,
  openId,
  onOpenChange,
  detailById,
  searchHint,
  initialSort = null,
  initialFilters = {},
  toolbar,
  refetchInterval,
  filterLabels = [],
  onRowPrefetch,
}: {
  /** Names the stored column choice and the query cache. */
  id: string
  title?: string
  columns: Column<T>[]
  source: Source<T>
  rowId: (row: T) => string
  /** The side panel for a picked row (uncontrolled). */
  detail?: (row: T, close: () => void) => ReactNode
  /** Controlled side panel selection (e.g. synced to a URL search param). */
  openId?: string | null
  onOpenChange?: (id: string | null) => void
  detailById?: (id: string, row: T | null, close: () => void) => ReactNode
  searchHint?: string
  initialSort?: ViewState["sort"]
  /** Filters on when the table opens (e.g. from a link). */
  initialFilters?: ViewState["filters"]
  toolbar?: ReactNode
  refetchInterval?: number
  /** The filters' names, shown in the toolbar during the first load so it does not jump. */
  filterLabels?: string[]
  /** Prefetch a row's detail on hover/focus. */
  onRowPrefetch?: (row: T) => void
}) {
  const { t, tx } = useI18n()
  const resolvedSearchHint = searchHint ?? tx("Search", "Tìm")
  const [q, setQ] = useState("")
  const [query, setQuery] = useState("")
  const [filters, setFilters] =
    useState<Record<string, string[]>>(initialFilters)
  const [sort, setSort] = useState(initialSort)
  const [page, setPage] = useState(0)
  const [size, setSize] = useState(50)
  const [picked, setPicked] = useState<T | null>(null)
  const [shown, setShown] = useShownColumns(id, columns)

  const controlled = openId !== undefined
  const hasDetail = Boolean(detail || detailById)

  // Search as the reader types, a moment after they stop.
  useEffect(() => {
    const t = setTimeout(() => {
      setQuery(q.trim().slice(0, MAX_SEARCH_LENGTH))
      setPage(0)
    }, 250)
    return () => clearTimeout(t)
  }, [q])

  const state: ViewState = { q: query, filters, sort, page, size }
  const data = useQuery({
    queryKey: ["view", id, state],
    queryFn: () => source(state),
    placeholderData: keepPreviousData,
    refetchInterval,
  })
  const rows = data.data?.rows ?? []
  const total = data.data?.total ?? 0
  const facets = data.data?.facets ?? []
  const pages = Math.max(1, Math.ceil(total / size))
  const visible = columns.filter((c) => shown.has(c.id))

  const sortBy = (c: Column<T>) => {
    if (!c.sortable) return
    setPage(0)
    setSort((s) =>
      s?.id === c.id
        ? s.desc
          ? { id: c.id, desc: false }
          : null
        : { id: c.id, desc: true },
    )
  }

  const activeId = controlled ? (openId ?? null) : picked ? rowId(picked) : null
  const closePanel = () => {
    if (controlled) onOpenChange?.(null)
    else setPicked(null)
  }
  const openRow = (row: T) => {
    if (controlled) onOpenChange?.(rowId(row))
    else setPicked(row)
  }

  const panelContent =
    activeId && hasDetail
      ? detailById
        ? detailById(
            activeId,
            rows.find((r) => rowId(r) === activeId) ?? null,
            closePanel,
          )
        : picked && detail
          ? detail(picked, closePanel)
          : null
      : null

  return (
    <div className="flex flex-col gap-3.5 text-[13px]">
      {title && (
        <h1 className="text-xl font-semibold tracking-tight text-foreground">
          {title}
        </h1>
      )}
      <div className="overflow-hidden rounded-lg border border-border bg-card">
        <TableToolbar
          className="border-b border-border px-3 py-2"
          search={q}
          onSearch={setQ}
          searchHint={resolvedSearchHint}
          filters={
            facets.length > 0
              ? facets
              : filterLabels.map((label) => ({ id: label, label, values: [] }))
          }
          selected={filters}
          onFilter={(facet, values) => {
            setPage(0)
            setFilters((f) => ({ ...f, [facet]: values }))
          }}
          sortFields={columns
            .filter((c) => c.sortable)
            .map((c) => ({ id: c.id, label: c.label }))}
          sort={sort}
          onSort={(s) => {
            setPage(0)
            setSort(s)
          }}
          count={data.isPending ? null : total}
          onClear={() => {
            setQ("")
            setPage(0)
            setFilters({})
          }}
          actions={
            <>
              {toolbar}
              <ColumnChooser
                columns={columns}
                shown={shown}
                onChange={setShown}
              />
            </>
          }
        />

        <div className="flex min-w-0 flex-col">
          <div className="overflow-x-auto">
            <table className="w-full text-[13px]">
              <thead className="bg-muted">
                <tr className="border-b border-border">
                  {visible.map((c) => (
                    <th
                      key={c.id}
                      className={cn(
                        "h-9 px-3 text-xs font-medium whitespace-nowrap text-muted-foreground",
                        c.align === "right" ? "text-right" : "text-left",
                      )}
                    >
                      {c.sortable ? (
                        <button
                          type="button"
                          onClick={() => sortBy(c)}
                          className={cn(
                            "inline-flex items-center gap-1 transition-colors hover:text-foreground",
                            sort?.id === c.id && "text-foreground",
                          )}
                        >
                          {c.label}
                          {sort?.id === c.id &&
                            (sort.desc ? (
                              <ArrowDown className="size-3 text-primary" />
                            ) : (
                              <ArrowUp className="size-3 text-primary" />
                            ))}
                        </button>
                      ) : (
                        c.label
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody
                className={cn(
                  "transition-opacity duration-150",
                  data.isPlaceholderData && "opacity-60",
                )}
              >
                {data.isPending &&
                  SKELETON_ROWS.map((i) => (
                    <tr
                      key={i}
                      className="border-b border-border-subtle last:border-0"
                    >
                      {visible.map((c, colIdx) => (
                        <td
                          key={c.id}
                          className={cn(
                            "px-3 py-2.5 align-middle whitespace-nowrap",
                            c.align === "right" && "text-right",
                          )}
                        >
                          <Skeleton
                            className={cn(
                              "my-[1.5px] h-4",
                              c.align === "right"
                                ? cn(
                                    "ml-auto",
                                    RIGHT_SKEL_WIDTHS[
                                      (i + colIdx) % RIGHT_SKEL_WIDTHS.length
                                    ],
                                  )
                                : LEFT_SKEL_WIDTHS[
                                    (i + colIdx * 2) % LEFT_SKEL_WIDTHS.length
                                  ],
                            )}
                          />
                        </td>
                      ))}
                    </tr>
                  ))}
                {data.isError && (
                  <tr>
                    <td
                      colSpan={visible.length}
                      className="px-3 py-10 text-center text-muted-foreground"
                    >
                      <span>
                        {tx(
                          "Could not load data. ",
                          "Không tải được dữ liệu. ",
                        )}
                      </span>
                      <button
                        type="button"
                        onClick={() => data.refetch()}
                        className="text-primary underline underline-offset-4 hover:text-primary-hover"
                      >
                        {t("common.retry")}
                      </button>
                    </td>
                  </tr>
                )}
                {data.isSuccess && rows.length === 0 && (
                  <tr>
                    <td
                      colSpan={visible.length}
                      className="px-3 py-12 text-center text-muted-foreground"
                    >
                      {tx("No rows found", "Không có dòng nào")}
                    </td>
                  </tr>
                )}
                {rows.map((row) => {
                  const key = rowId(row)
                  const active = activeId !== null && activeId === key
                  return (
                    <tr
                      key={key}
                      onMouseEnter={
                        onRowPrefetch ? () => onRowPrefetch(row) : undefined
                      }
                      onFocus={
                        onRowPrefetch ? () => onRowPrefetch(row) : undefined
                      }
                      // A row that opens is reached with Tab and opened with Enter or Space.
                      tabIndex={hasDetail ? 0 : undefined}
                      onClick={
                        hasDetail
                          ? (event) => {
                              if (
                                event.target instanceof Element &&
                                event.target.closest("a, button")
                              )
                                return
                              openRow(row)
                            }
                          : undefined
                      }
                      onKeyDown={
                        hasDetail
                          ? (event) => {
                              if (
                                event.target !== event.currentTarget ||
                                (event.key !== "Enter" && event.key !== " ")
                              )
                                return
                              event.preventDefault()
                              openRow(row)
                            }
                          : undefined
                      }
                      className={cn(
                        "border-b border-border-subtle transition-colors last:border-0",
                        hasDetail &&
                          "cursor-pointer hover:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring",
                        active && "bg-accent hover:bg-accent",
                      )}
                    >
                      {visible.map((c) => (
                        <td
                          key={c.id}
                          className={cn(
                            "px-3 py-2.5 align-middle whitespace-nowrap",
                            c.align === "right" && "text-right tabular-nums",
                            c.className,
                          )}
                        >
                          {c.cell(row)}
                        </td>
                      ))}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <Pager
            page={page}
            pages={pages}
            size={size}
            onPage={setPage}
            onSize={(s) => {
              setSize(s)
              setPage(0)
            }}
          />
        </div>
      </div>

      {/* The row's detail: a modal sheet, so a click outside or Esc closes it. */}
      <Sheet
        open={!!panelContent}
        onOpenChange={(open) => {
          if (!open) closePanel()
        }}
      >
        <SheetContent
          showCloseButton={false}
          aria-describedby={undefined}
          className="w-full gap-0 sm:max-w-[52rem]"
        >
          <div className="flex h-12 shrink-0 items-center justify-between border-b px-3">
            <SheetTitle className="sr-only">
              {tx("Details", "Chi tiết")}
            </SheetTitle>
            <span />
            <SheetClose asChild>
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={t("common.close")}
              >
                <X className="size-4" />
              </Button>
            </SheetClose>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5 text-[13px]">
            {panelContent}
          </div>
        </SheetContent>
      </Sheet>
    </div>
  )
}

function ColumnChooser<T>({
  columns,
  shown,
  onChange,
}: {
  columns: Column<T>[]
  shown: Set<string>
  onChange: (s: Set<string>) => void
}) {
  const { tx } = useI18n()
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm">
          <Columns3 className="size-3.5" />
          {tx("Columns", "Cột")}{" "}
          <span className="text-muted-foreground tabular-nums">
            {shown.size}/{columns.length}
          </span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {columns.map((c) => (
          <DropdownMenuCheckboxItem
            key={c.id}
            checked={shown.has(c.id)}
            onSelect={(e) => e.preventDefault()}
            onCheckedChange={() => {
              const n = new Set(shown)
              n.has(c.id) ? n.delete(c.id) : n.add(c.id)
              if (n.size > 0) onChange(n)
            }}
          >
            {c.label}
          </DropdownMenuCheckboxItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function Pager({
  page,
  pages,
  size,
  onPage,
  onSize,
}: {
  page: number
  pages: number
  size: number
  onPage: (p: number) => void
  onSize: (s: number) => void
}) {
  const { tx } = useI18n()
  return (
    <div className="flex flex-wrap items-center justify-end gap-4 border-t border-border px-3 py-2 text-xs">
      <div className="flex items-center gap-2">
        <span className="text-muted-foreground">
          {tx("Rows per page", "Số dòng mỗi trang")}
        </span>
        <Select value={String(size)} onValueChange={(v) => onSize(Number(v))}>
          <SelectTrigger size="sm" className="h-7 w-20 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {SIZES.map((s) => (
              <SelectItem key={s} value={String(s)}>
                {s}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <span className="tabular-nums text-muted-foreground">
        {tx(`Page ${page + 1} of ${pages}`, `Trang ${page + 1} / ${pages}`)}
      </span>
      <div className="flex gap-1">
        {(
          [
            [ChevronsLeft, 0, tx("First page", "Trang đầu")],
            [ChevronLeft, page - 1, tx("Previous page", "Trang trước")],
            [ChevronRight, page + 1, tx("Next page", "Trang sau")],
            [ChevronsRight, pages - 1, tx("Last page", "Trang cuối")],
          ] as const
        ).map(([Icon, to, label]) => (
          <Button
            key={label}
            variant="outline"
            size="icon"
            className="size-7"
            aria-label={label}
            disabled={to < 0 || to >= pages || to === page}
            onClick={() => onPage(to)}
          >
            <Icon className="size-3.5" />
          </Button>
        ))}
      </div>
    </div>
  )
}

/** The columns a reader chose, kept in this browser per table. */
function useShownColumns<T>(id: string, columns: Column<T>[]) {
  const key = `view-columns:${id}`
  const initial = useMemo(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(key) ?? "null")
      if (Array.isArray(saved)) return new Set<string>(saved)
    } catch {
      // nothing saved, or storage blocked
    }
    return new Set(columns.filter((c) => !c.hidden).map((c) => c.id))
  }, [key, columns])
  const [shown, setShownState] = useState(initial)
  const setShown = (s: Set<string>) => {
    setShownState(s)
    try {
      localStorage.setItem(key, JSON.stringify([...s]))
    } catch {
      // storage blocked: the choice lasts for this page
    }
  }
  return [shown, setShown] as const
}

// ------------------------------------------------------------------ a source over rows in hand

/** Search, filter, sort and page rows already in the browser (the mock, or a short list). */
export function localSource<T>(
  load: () => Promise<T[]>,
  opts: LocalQuery<T>,
): Source<T> {
  return async (s) => {
    const { rows, facets } = queryRows(await load(), s, opts)
    return {
      rows: rows.slice(s.page * s.size, (s.page + 1) * s.size),
      total: rows.length,
      facets,
    }
  }
}
