import { useQuery } from "@tanstack/react-query"
import { createFileRoute, useNavigate } from "@tanstack/react-router"
import { Pause, Play } from "lucide-react"
import { useEffect, useMemo, useState } from "react"

import { getAccounts, getNames, getTransactions } from "@/api/ekyc"
import type { Transaction } from "@/api/types"
import { Button } from "@/components/ui/button"
import { dateTime, time, vnd, vndShort } from "@/lib/format"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/network")({
  component: Network,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Mạng lưới · Agentic KYC/AML" }] }),
})

type Txn = Transaction & { alert: string | null }
const W = 900
const H = 520
const HOUR = 3_600_000

/** A plain force layout, run once: accounts that trade often end up close together. */
function layout(ids: string[], txns: Txn[]) {
  const pos = new Map(
    ids.map((id, i) => {
      const a = (i / ids.length) * Math.PI * 2
      return [
        id,
        {
          x: W / 2 + Math.cos(a) * 240,
          y: H / 2 + Math.sin(a) * 220,
          vx: 0,
          vy: 0,
        },
      ]
    }),
  )
  const links = new Map<string, number>()
  for (const t of txns) {
    if (!t.from || !t.to) continue
    const k = t.from < t.to ? `${t.from}|${t.to}` : `${t.to}|${t.from}`
    links.set(k, (links.get(k) ?? 0) + 1)
  }
  // Fruchterman–Reingold: repulsion k²/d between every pair, attraction d²/k along links,
  // each step's move capped by a cooling temperature.
  const nodes = [...pos.values()]
  const k = Math.sqrt((W * H) / Math.max(1, nodes.length)) * 0.95
  let temp = W / 8
  for (let step = 0; step < 250; step++) {
    for (const n of nodes) {
      n.vx = 0
      n.vy = 0
    }
    for (let i = 0; i < nodes.length; i++)
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i]
        const b = nodes[j]
        const dx = a.x - b.x
        const dy = a.y - b.y
        const d = Math.max(1, Math.sqrt(dx * dx + dy * dy))
        const f = (k * k) / d
        a.vx += (dx / d) * f
        a.vy += (dy / d) * f
        b.vx -= (dx / d) * f
        b.vy -= (dy / d) * f
      }
    for (const [key, n] of links) {
      const [p, q] = key.split("|")
      const a = pos.get(p)
      const b = pos.get(q)
      if (!a || !b) continue
      const dx = a.x - b.x
      const dy = a.y - b.y
      const d = Math.max(1, Math.sqrt(dx * dx + dy * dy))
      const f = ((d * d) / k) * Math.min(2, 0.5 + n * 0.25)
      a.vx -= (dx / d) * f
      a.vy -= (dy / d) * f
      b.vx += (dx / d) * f
      b.vy += (dy / d) * f
    }
    for (const n of nodes) {
      // a weak pull to the middle keeps loners on screen
      n.vx += (W / 2 - n.x) * 0.05
      n.vy += (H / 2 - n.y) * 0.05
      const d = Math.max(1, Math.sqrt(n.vx * n.vx + n.vy * n.vy))
      n.x = Math.min(W - 40, Math.max(40, n.x + (n.vx / d) * Math.min(d, temp)))
      n.y = Math.min(H - 30, Math.max(30, n.y + (n.vy / d) * Math.min(d, temp)))
    }
    temp = Math.max(1, temp * 0.97)
  }
  return pos
}

function Network() {
  const navigate = useNavigate()
  const txns = useQuery({
    queryKey: ["transactions", "network"],
    queryFn: () => getTransactions({ sort: "at", dir: "asc", limit: 20000 }),
  })
  const names = useQuery({ queryKey: ["names"], queryFn: getNames })
  const accounts = useQuery({
    queryKey: ["accounts", "network"],
    queryFn: () => getAccounts({ status: "all" }),
  })

  const all = txns.data?.items ?? []
  const ids = useMemo(() => Object.keys(names.data ?? {}), [names.data])
  // Laid out once the transactions are in, keyed by the account list only, so new transactions
  // do not shuffle the picture.
  const loaded = all.length > 0
  // biome-ignore lint/correctness/useExhaustiveDependencies: layout once per account set
  const pos = useMemo(() => layout(ids, all), [ids, loaded])

  const start = all.length ? new Date(all[0].at).getTime() : 0
  const end = all.length ? new Date(all[all.length - 1].at).getTime() : 0
  const [t, setT] = useState<number | null>(null)
  const [playing, setPlaying] = useState(false)
  const now = t ?? end

  useEffect(() => {
    if (!playing) return
    const id = setInterval(() => {
      setT((prev) => {
        const next = (prev ?? start) + HOUR / 3
        if (next >= end) {
          setPlaying(false)
          return null
        }
        return next
      })
    }, 120)
    return () => clearInterval(id)
  }, [playing, start, end])

  const until = all.filter((x) => new Date(x.at).getTime() <= now)
  const recent = until.filter((x) => new Date(x.at).getTime() > now - HOUR)
  const flaggedSoFar = new Set<string>()
  for (const x of until)
    if (x.alert) {
      if (x.from) flaggedSoFar.add(x.from)
      if (x.to) flaggedSoFar.add(x.to)
    }
  const locked = new Set(
    (accounts.data?.items ?? [])
      .filter((a) => a.status === "locked")
      .map((a) => a.id),
  )
  const alertAccounts = new Set(
    (accounts.data?.items ?? [])
      .filter((a) => a.open_alerts > 0 || a.status === "locked")
      .map((a) => a.id),
  )

  // Edge weight: total amount between two accounts so far.
  const edges = new Map<
    string,
    { a: string; b: string; amount: number; hot: boolean; flagged: boolean }
  >()
  for (const x of until) {
    if (!x.from || !x.to) continue
    const k = `${x.from}|${x.to}`
    const e = edges.get(k) ?? {
      a: x.from,
      b: x.to,
      amount: 0,
      hot: false,
      flagged: false,
    }
    e.amount += x.amount
    if (new Date(x.at).getTime() > now - HOUR) e.hot = true
    if (x.alert) e.flagged = true
    edges.set(k, e)
  }
  const max = Math.max(1, ...[...edges.values()].map((e) => e.amount))
  const replaying = t !== null
  // Focus on the flagged accounts and the money of their alerts; everything else is faint context.
  const flagged = replaying ? flaggedSoFar : alertAccounts
  const near = new Set(flagged)
  for (const e of edges.values())
    if (e.flagged) {
      near.add(e.a)
      near.add(e.b)
    }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-2xl font-semibold tracking-tight">
          Mạng lưới
        </h1>
        <span className="text-sm tabular-nums text-muted-foreground">
          {all.length ? dateTime(new Date(now).toISOString()) : ""}
        </span>
      </div>

      <div className="grid gap-8 xl:grid-cols-[1fr_300px]">
        <div className="flex flex-col gap-3">
          <div>
            <svg
              viewBox={`0 0 ${W} ${H}`}
              className="w-full"
              role="img"
              aria-label="Mạng lưới chuyển tiền"
            >
              {[...edges.values()].map((e) => {
                const a = pos.get(e.a)
                const b = pos.get(e.b)
                if (!a || !b) return null
                return (
                  <line
                    key={`${e.a}|${e.b}`}
                    x1={a.x}
                    y1={a.y}
                    x2={b.x}
                    y2={b.y}
                    stroke={
                      e.flagged && flaggedSoFar.has(e.a)
                        ? "var(--outcome-red)"
                        : "currentColor"
                    }
                    strokeOpacity={e.flagged ? 0.8 : e.hot ? 0.3 : 0.06}
                    strokeWidth={0.5 + (e.amount / max) * 4}
                  />
                )
              })}
              {ids.map((id) => {
                const p = pos.get(id)
                if (!p) return null
                const hit = flagged.has(id)
                const context = !near.has(id)
                const isLocked = !replaying && locked.has(id)
                return (
                  // biome-ignore lint/a11y/noStaticElementInteractions: a mouse shortcut; every account is also reachable from the accounts table
                  <g
                    key={id}
                    className="cursor-pointer"
                    onClick={() =>
                      navigate({ to: "/accounts", search: { open: id } })
                    }
                  >
                    <title>{names.data?.[id]?.holder}</title>
                    <circle
                      cx={p.x}
                      cy={p.y}
                      r={hit ? 7 : context ? 3 : 4.5}
                      opacity={context ? 0.25 : 1}
                      fill={
                        isLocked
                          ? "var(--background)"
                          : hit
                            ? "var(--outcome-red)"
                            : "var(--foreground)"
                      }
                      stroke={isLocked ? "var(--outcome-red)" : "none"}
                      strokeWidth={2}
                    />
                    {hit && (
                      <text
                        x={p.x + 10}
                        y={p.y}
                        dy="0.35em"
                        className="fill-foreground text-[11px]"
                        stroke="var(--background)"
                        strokeWidth={3}
                        paintOrder="stroke"
                      >
                        {names.data?.[id]?.holder}
                      </text>
                    )}
                  </g>
                )
              })}
            </svg>
          </div>
          <div className="flex items-center gap-3">
            <Button
              variant="outline"
              size="icon-sm"
              aria-label={playing ? "Dừng" : "Phát lại"}
              onClick={() => {
                if (!playing && t === null) setT(start)
                setPlaying(!playing)
              }}
            >
              {playing ? <Pause /> : <Play />}
            </Button>
            <input
              type="range"
              min={start}
              max={end}
              step={HOUR / 6}
              value={now}
              onChange={(e) => {
                setPlaying(false)
                const v = Number(e.target.value)
                setT(v >= end ? null : v)
              }}
              className="flex-1 accent-foreground"
              aria-label="Thời điểm"
            />
          </div>
          <p className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground">
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-foreground" /> Tài khoản
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-outcome-red" /> Có cảnh
              báo
            </span>
            {!replaying && (
              <span className="inline-flex items-center gap-1.5">
                <span className="size-2 rounded-full border-2 border-outcome-red" />{" "}
                Đã khoá
              </span>
            )}
          </p>
        </div>

        <aside className="flex flex-col gap-3">
          <h2 className="text-sm font-semibold">
            Giờ gần nhất{" "}
            <span className="font-normal text-muted-foreground tabular-nums">
              · {recent.length} giao dịch
            </span>
          </h2>
          <ul className="flex max-h-[600px] flex-col divide-y overflow-y-auto border-y text-sm">
            {[...recent]
              .reverse()
              .slice(0, 60)
              .map((x) => (
                <li key={x.id} className="flex flex-col gap-0.5 py-2">
                  <span className="flex justify-between gap-2">
                    <span className="truncate">
                      {x.from ? names.data?.[x.from]?.holder : "Ngân hàng khác"}{" "}
                      → {x.to ? names.data?.[x.to]?.holder : "Ngân hàng khác"}
                    </span>
                    <span
                      className="shrink-0 tabular-nums"
                      title={vnd(x.amount)}
                    >
                      {vndShort(x.amount)}
                    </span>
                  </span>
                  <span
                    className={cn(
                      "flex items-center gap-1.5 text-xs text-muted-foreground",
                    )}
                  >
                    {time(x.at)}
                    {x.alert && (
                      <span className="size-1.5 rounded-full bg-outcome-red" />
                    )}
                  </span>
                </li>
              ))}
          </ul>
        </aside>
      </div>
    </div>
  )
}
