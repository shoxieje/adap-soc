import type { Transaction } from "@/api/types"
import { moneyShort } from "@/lib/format"
import { useI18n } from "@/lib/i18n"

type Names = Record<string, { holder: string; number: string }>

/**
 * One account and everyone it traded with in the window: money in on the left, money out on
 * the right, line weight by amount. Monochrome; the account under review is the filled dot.
 */
export function EgoGraph({
  center,
  transactions,
  names,
  onPick,
}: {
  center: string
  transactions: Transaction[]
  names: Names
  onPick?: (accountId: string) => void
}) {
  const { tx } = useI18n()
  const inbound = new Map<string, number>()
  const outbound = new Map<string, number>()
  for (const t of transactions) {
    if (t.to === center)
      inbound.set(
        t.from ?? "ext-in",
        (inbound.get(t.from ?? "ext-in") ?? 0) + t.amount,
      )
    if (t.from === center)
      outbound.set(
        t.to ?? "ext-out",
        (outbound.get(t.to ?? "ext-out") ?? 0) + t.amount,
      )
  }
  const ins = [...inbound].sort((a, b) => b[1] - a[1]).slice(0, 12)
  const outs = [...outbound].sort((a, b) => b[1] - a[1]).slice(0, 12)
  const max = Math.max(1, ...ins.map((x) => x[1]), ...outs.map((x) => x[1]))

  const W = 720
  const rows = Math.max(ins.length, outs.length, 3)
  const H = Math.max(220, rows * 34 + 40)
  const cx = W / 2
  const cy = H / 2
  const y = (i: number, n: number) =>
    n <= 1 ? cy : 30 + (i * (H - 60)) / (n - 1)
  const label = (id: string) =>
    id.startsWith("ext")
      ? tx("External bank", "Ngân hàng khác")
      : (names[id]?.holder ?? id)
  const currency = transactions[0]?.currency
  const width = (amount: number) => 1 + (amount / max) * 5

  const side = (list: [string, number][], dir: "in" | "out") =>
    list.map(([id, amount], i) => {
      const x = dir === "in" ? 150 : W - 150
      const yy = y(i, list.length)
      const ext = id.startsWith("ext")
      return (
        // biome-ignore lint/a11y/noStaticElementInteractions: a mouse shortcut; every account is also reachable from the accounts table
        <g
          key={`${dir}-${id}`}
          className={onPick && !ext ? "cursor-pointer" : undefined}
          onClick={() => !ext && onPick?.(id)}
        >
          <path
            d={
              dir === "in"
                ? `M${x},${yy} C${cx - 80},${yy} ${cx - 80},${cy} ${cx - 10},${cy}`
                : `M${cx + 10},${cy} C${cx + 80},${cy} ${cx + 80},${yy} ${x},${yy}`
            }
            fill="none"
            stroke="currentColor"
            strokeOpacity={0.35}
            strokeWidth={width(amount)}
            markerEnd="url(#ego-arrow)"
          />
          <circle
            cx={x}
            cy={yy}
            r={4}
            className="fill-background"
            stroke="currentColor"
            strokeDasharray={ext ? "2 2" : undefined}
          />
          <text
            x={dir === "in" ? x - 10 : x + 10}
            y={yy}
            dy="0.35em"
            textAnchor={dir === "in" ? "end" : "start"}
            className="fill-foreground text-[11px]"
          >
            {label(id)}
            <tspan className="fill-muted-foreground">
              {" "}
              {moneyShort(amount, currency)}
            </tspan>
          </text>
        </g>
      )
    })

  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      className="w-full text-foreground"
      role="img"
      aria-label={tx("Account money flow", "Dòng tiền của tài khoản")}
    >
      <defs>
        <marker
          id="ego-arrow"
          viewBox="0 0 10 10"
          refX="9"
          refY="5"
          markerWidth="8"
          markerHeight="8"
          markerUnits="userSpaceOnUse"
          orient="auto-start-reverse"
        >
          <path d="M0,0 L10,5 L0,10 z" className="fill-muted-foreground" />
        </marker>
      </defs>
      <text
        x={150}
        y={12}
        textAnchor="middle"
        className="fill-muted-foreground text-[11px]"
      >
        {tx("Money in", "Tiền vào")}
      </text>
      <text
        x={W - 150}
        y={12}
        textAnchor="middle"
        className="fill-muted-foreground text-[11px]"
      >
        {tx("Money out", "Tiền ra")}
      </text>
      {side(ins, "in")}
      {side(outs, "out")}
      <circle cx={cx} cy={cy} r={9} className="fill-foreground" />
      <text
        x={cx}
        y={cy + 24}
        textAnchor="middle"
        className="fill-foreground text-[12px] font-medium"
      >
        {label(center)}
      </text>
    </svg>
  )
}
