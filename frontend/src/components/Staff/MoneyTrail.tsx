import type { Transaction } from "@/api/types"
import { moneyShort } from "@/lib/format"
import { useI18n } from "@/lib/i18n"

type Names = Record<string, { holder: string; number: string }>

const PER_NODE = 3 // onward payees shown under each receiver; the rest fold into "+n"

/**
 * Where the money went, two steps out: the account, the people it paid in the alert, and whom
 * each of them paid next. A tree read left to right, line weight by amount.
 */
export function MoneyTrail({
  center,
  transactions,
  onward,
  names,
}: {
  center: string
  transactions: Transaction[]
  onward: Transaction[]
  names: Names
}) {
  const { tx } = useI18n()
  const sum = (list: Transaction[], key: (t: Transaction) => string) => {
    const m = new Map<string, number>()
    for (const t of list) m.set(key(t), (m.get(key(t)) ?? 0) + t.amount)
    return [...m].sort((a, b) => b[1] - a[1])
  }
  const hop1 = sum(
    transactions.filter((t) => t.from === center && t.to),
    (t) => t.to as string,
  )
  if (hop1.length === 0) return null
  const tree = hop1.map(([id, amount]) => {
    const next = sum(
      onward.filter((t) => t.from === id && t.to !== center),
      (t) => t.to ?? "ext",
    )
    return {
      id,
      amount,
      next: next.slice(0, PER_NODE),
      more: next.length - PER_NODE,
    }
  })
  const max = Math.max(
    1,
    ...hop1.map((x) => x[1]),
    ...tree.flatMap((n) => n.next.map((x) => x[1])),
  )
  const currency = transactions[0]?.currency
  const width = (a: number) => 1 + (a / max) * 5
  const label = (id: string) =>
    id === "ext"
      ? tx("External bank", "Ngân hàng khác")
      : (names[id]?.holder ?? id)

  const ROW = 26
  const leaves = tree.map((n) =>
    Math.max(1, n.next.length + (n.more > 0 ? 1 : 0)),
  )
  const H = leaves.reduce((a, b) => a + b, 0) * ROW + 16
  const W = 760
  const X0 = 8
  const X1 = 300
  const X2 = 560
  const LABEL = 180 // room for a receiver's name and amount before the next lines start
  let row = 0
  const placed = tree.map((n, i) => {
    const top = row
    row += leaves[i]
    return { ...n, y: 8 + (top + leaves[i] / 2) * ROW, top }
  })
  const cy = H / 2

  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      className="w-full text-foreground"
      role="img"
      aria-label={tx(
        "Where the money went, two steps out",
        "Tiền đi đâu, hai bước",
      )}
    >
      <circle cx={X0 + 4} cy={cy} r={6} className="fill-foreground" />
      <text
        x={X0}
        y={cy + 20}
        className="fill-foreground text-[12px] font-medium"
      >
        {label(center)}
      </text>
      {placed.map((n) => (
        <g key={n.id}>
          <path
            d={`M${X0 + 10},${cy} C${X1 - 120},${cy} ${X1 - 120},${n.y} ${X1 - 6},${n.y}`}
            fill="none"
            stroke="currentColor"
            strokeOpacity={0.35}
            strokeWidth={width(n.amount)}
          />
          <circle
            cx={X1}
            cy={n.y}
            r={4}
            className="fill-background"
            stroke="currentColor"
          />
          <text
            x={X1 + 10}
            y={n.y}
            dy="0.35em"
            className="fill-foreground text-[11px]"
          >
            {label(n.id)}
            <tspan className="fill-muted-foreground">
              {" "}
              {moneyShort(n.amount, currency)}
            </tspan>
          </text>
          {n.next.map(([to, amount], j) => {
            const y = 8 + (n.top + j + 0.5) * ROW
            return (
              <g key={to}>
                <path
                  d={`M${X1 + LABEL},${n.y} C${X2 - 70},${n.y} ${X2 - 70},${y} ${X2 - 5},${y}`}
                  fill="none"
                  stroke="currentColor"
                  strokeOpacity={0.2}
                  strokeWidth={width(amount)}
                />
                <circle
                  cx={X2}
                  cy={y}
                  r={3}
                  className="fill-background"
                  stroke="currentColor"
                  strokeOpacity={0.6}
                  strokeDasharray={to === "ext" ? "2 2" : undefined}
                />
                <text
                  x={X2 + 9}
                  y={y}
                  dy="0.35em"
                  className="fill-muted-foreground text-[11px]"
                >
                  {label(to)} {moneyShort(amount, currency)}
                </text>
              </g>
            )
          })}
          {n.more > 0 && (
            <text
              x={X2 + 9}
              y={8 + (n.top + n.next.length + 0.5) * ROW}
              dy="0.35em"
              className="fill-muted-foreground text-[11px]"
            >
              {tx(`+${n.more} more`, `+${n.more} người khác`)}
            </text>
          )}
        </g>
      ))}
    </svg>
  )
}
