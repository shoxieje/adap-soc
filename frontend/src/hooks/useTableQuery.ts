import { useState } from "react"

import type {
  Facet,
  Sort,
  SortField,
  TableToolbarProps,
} from "@/components/Common/TableToolbar"

/** How to search, filter and sort rows already in the browser. */
export interface LocalQuery<T> {
  text: (row: T) => string
  facets: {
    id: string
    label: string
    value: (row: T) => string
    labelOf?: (value: string) => string
    /** Values in this order, each listed even at zero; otherwise the most common first. */
    order?: string[]
  }[]
  sort: Record<string, (row: T) => number | string>
}

/**
 * The rows that match a search and the filters, sorted, and each filter's values counted over
 * the rows the other filters leave.
 */
export function queryRows<T>(
  all: T[],
  state: { q: string; filters: Record<string, string[]>; sort: Sort | null },
  opts: LocalQuery<T>,
): { rows: T[]; facets: Facet[] } {
  const needle = state.q.trim().toLowerCase()
  const pass = (row: T, skip?: string) =>
    (!needle || opts.text(row).toLowerCase().includes(needle)) &&
    opts.facets.every((f) => {
      const on = state.filters[f.id] ?? []
      return f.id === skip || on.length === 0 || on.includes(f.value(row))
    })
  let rows = all.filter((r) => pass(r))
  const key = state.sort ? opts.sort[state.sort.id] : undefined
  if (state.sort && key) {
    const dir = state.sort.desc ? -1 : 1
    rows = [...rows].sort((a, b) => {
      const ka = key(a)
      const kb = key(b)
      return ka > kb ? dir : ka < kb ? -dir : 0
    })
  }
  const facets = opts.facets.map((f) => {
    const counts = new Map<string, number>(f.order?.map((v) => [v, 0]))
    for (const r of all)
      if (pass(r, f.id))
        counts.set(f.value(r), (counts.get(f.value(r)) ?? 0) + 1)
    for (const v of state.filters[f.id] ?? [])
      if (!counts.has(v)) counts.set(v, 0)
    const values = f.order
      ? [...counts]
      : [...counts].sort((a, b) => b[1] - a[1])
    return {
      id: f.id,
      label: f.label,
      values: values.map(([value, count]) => ({
        value,
        label: f.labelOf?.(value) ?? value,
        count,
      })),
    }
  })
  return { rows, facets }
}

/**
 * Search, filters and sort over a list a page already holds, for a list that is not a
 * StaffTable. Spread `toolbar` onto <TableToolbar />.
 */
export function useTableQuery<T>(
  all: T[],
  opts: Omit<LocalQuery<T>, "sort"> & {
    sort: (SortField & { key: (row: T) => number | string })[]
    initialSort: Sort
    searchHint?: string
  },
) {
  const [q, setQ] = useState("")
  const [filters, setFilters] = useState<Record<string, string[]>>({})
  const [sort, setSort] = useState<Sort | null>(opts.initialSort)

  const { rows, facets } = queryRows(
    all,
    { q, filters, sort },
    { ...opts, sort: Object.fromEntries(opts.sort.map((f) => [f.id, f.key])) },
  )

  const toolbar: Omit<TableToolbarProps, "count"> = {
    search: q,
    onSearch: setQ,
    searchHint: opts.searchHint,
    filters: facets,
    selected: filters,
    onFilter: (id, values) => setFilters((f) => ({ ...f, [id]: values })),
    sortFields: opts.sort.map(({ id, label }) => ({ id, label })),
    sort,
    onSort: setSort,
    onClear: () => {
      setQ("")
      setFilters({})
    },
  }
  return { rows, toolbar }
}
