import {
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type SimulationNodeDatum,
} from "d3-force"
import { useMemo, useState } from "react"

import type { Cluster } from "@/api/types"
import { moneyShort } from "@/lib/format"
import { ranker, tone } from "./NetworkMap"

const ASPECT = 0.62

type Kind = "alert" | "shared" | "leaf" | "fold"

/** More leaves than this on one flagged account fold into a "+N"; a large cluster folds all. */
const FOLD = 3
const FOLD_ALL = 6 // flagged accounts

interface Node extends SimulationNodeDatum {
  id: string
  kind: Kind
  label: string
  title: string
  score: number | null
}
interface Flow {
  source: Node
  target: Node
  amount: number
  count: number
}

/**
 * One cluster drawn alone, as money-flow tools draw a case (Chainalysis Reactor, Linkurious):
 * flagged accounts toned by score; an account two or more of them paid or were paid by is the
 * reason they are one cluster, so it is drawn and named; the accounts only one flagged account
 * traded with are small, and fold into a "+N" beside it when there are many. Arrows point the way the money went, their width is
 * the amount, and the larger flows carry it.
 */
function build(c: Cluster) {
  const alerts = new Set(c.alerts.map((a) => a.account_id))
  const holder = new Map(c.nodes.map((n) => [n.id, n.holder]))
  const score = new Map(c.nodes.map((n) => [n.id, n.score]))
  // Which flagged accounts each other account traded with.
  const touches = new Map<string, Set<string>>()
  for (const e of c.edges)
    for (const [x, y] of [
      [e.source, e.target],
      [e.target, e.source],
    ])
      if (alerts.has(x) && !alerts.has(y))
        touches.set(y, (touches.get(y) ?? new Set()).add(x))
  const shared = new Set(
    [...touches].filter(([, s]) => s.size > 1).map(([id]) => id),
  )
  // A leaf is drawn on its own, or folds into its one flagged account's "+N" when it has many.
  const owner = (id: string) => [...(touches.get(id) ?? [])][0] ?? ""
  const leaves = new Map<string, number>()
  for (const id of touches.keys())
    if (!shared.has(id)) leaves.set(owner(id), (leaves.get(owner(id)) ?? 0) + 1)
  const fold = alerts.size > FOLD_ALL ? 0 : FOLD
  const foldOf = (id: string) =>
    alerts.has(id) || shared.has(id) || (leaves.get(owner(id)) ?? 0) <= fold
      ? id
      : `fold:${owner(id)}`

  const nodes = new Map<string, Node>()
  const add = (id: string, kind: Kind, label: string, title: string) => {
    if (!nodes.has(id))
      nodes.set(id, { id, kind, label, title, score: score.get(id) ?? null })
  }
  for (const id of alerts)
    add(id, "alert", holder.get(id) ?? id, `${holder.get(id) ?? id} · ${id}`)
  for (const id of shared)
    add(id, "shared", holder.get(id) ?? id, `${holder.get(id) ?? id} · ${id}`)
  const folded = new Map<string, number>()
  for (const id of touches.keys()) {
    if (shared.has(id)) continue
    const f = foldOf(id)
    if (f === id)
      add(id, "leaf", holder.get(id) ?? id, `${holder.get(id) ?? id} · ${id}`)
    else folded.set(f, (folded.get(f) ?? 0) + 1)
  }
  for (const [f, k] of folded)
    add(
      f,
      "fold",
      `+${k}`,
      `${k} tài khoản chỉ giao dịch với một tài khoản trong nhóm`,
    )

  const flows = new Map<string, Flow>()
  for (const e of c.edges) {
    const s = nodes.get(foldOf(e.source))
    const t = nodes.get(foldOf(e.target))
    if (!s || !t || s === t) continue
    const key = `${s.id}>${t.id}`
    const f = flows.get(key) ?? { source: s, target: t, amount: 0, count: 0 }
    f.amount += e.amount_usd
    f.count += e.count
    flows.set(key, f)
  }

  const list = [...nodes.values()]
  list.forEach((n, i) => {
    n.x = Math.cos(i * 2.4) * 30 * Math.sqrt(i)
    n.y = Math.sin(i * 2.4) * 30 * Math.sqrt(i)
  })
  forceSimulation<Node>(list)
    .force(
      "link",
      forceLink<Node, Flow>([...flows.values()]).distance((f) =>
        [f.source.kind, f.target.kind].some((k) => k === "fold" || k === "leaf")
          ? 70
          : 120,
      ),
    )
    .force("charge", forceManyBody<Node>().strength(-420))
    .force("collide", forceCollide<Node>(34))
    .force("x", forceX<Node>(0).strength(0.05))
    .force("y", forceY<Node>(0).strength(0.05 / ASPECT))
    .stop()
    .tick(300)
  return { nodes: list, flows: [...flows.values()] }
}

export function ClusterFocus({ cluster }: { cluster: Cluster }) {
  const { nodes, flows } = useMemo(() => build(cluster), [cluster])
  const rank = useMemo(
    () => ranker(cluster.alerts.map((a) => a.score)),
    [cluster],
  )
  const [hover, setHover] = useState<string | null>(null)

  const xs = nodes.map((n) => n.x ?? 0)
  const ys = nodes.map((n) => n.y ?? 0)
  const pad = 70
  const [x0, x1] = [Math.min(...xs) - pad, Math.max(...xs) + pad]
  const [y0, y1] = [Math.min(...ys) - pad, Math.max(...ys) + pad]
  const w = Math.max(x1 - x0, (y1 - y0) / ASPECT, 420)
  const h = w * ASPECT
  const vx = (x0 + x1) / 2 - w / 2
  const vy = (y0 + y1) / 2 - h / 2
  const u = w / 900 // one screen pixel at the frame's usual width
  const max = Math.max(1, ...flows.map((f) => f.amount))
  const width = (a: number) => (1 + 5 * Math.sqrt(a / max)) * u
  const both = new Set(flows.map((f) => `${f.source.id}>${f.target.id}`))
  const radius = (n: Node) =>
    (n.kind === "alert"
      ? 9 + 5 * rank(n.score)
      : n.kind === "shared"
        ? 9
        : n.kind === "leaf"
          ? 5
          : 13) * u
  const lit = (f: Flow) =>
    hover !== null && (f.source.id === hover || f.target.id === hover)

  return (
    <svg
      viewBox={`${vx} ${vy} ${w} ${h}`}
      className="w-full select-none"
      style={{ aspectRatio: `1 / ${ASPECT}` }}
      role="img"
      aria-label="Dòng tiền trong nhóm"
    >
      <defs>
        <marker
          id="flow-arrow"
          viewBox="0 0 10 10"
          refX="10"
          refY="5"
          markerWidth="6"
          markerHeight="6"
          orient="auto-start-reverse"
          markerUnits="userSpaceOnUse"
        >
          <path d="M0,0 L10,5 L0,10 z" fill="var(--muted-foreground)" />
        </marker>
      </defs>
      {flows.map((f) => {
        const sx = f.source.x ?? 0
        const sy = f.source.y ?? 0
        const tx = f.target.x ?? 0
        const ty = f.target.y ?? 0
        const d = Math.max(1, Math.hypot(tx - sx, ty - sy))
        // Stop at the target's edge so the arrow shows; bend when money also went back.
        const r = radius(f.target) + 2 * u
        const ex = tx - ((tx - sx) / d) * r
        const ey = ty - ((ty - sy) / d) * r
        const back = both.has(`${f.target.id}>${f.source.id}`)
        const bend = back ? 0.18 * d : 0
        const mx = (sx + ex) / 2 + (-(ty - sy) / d) * bend
        const my = (sy + ey) / 2 + ((tx - sx) / d) * bend
        const on = lit(f)
        // An amount only where there is room for it along the line.
        const strong = f.amount >= max * 0.2 && d > 90 * u
        return (
          <g key={`${f.source.id}>${f.target.id}`}>
            <title>
              {`${f.source.label} → ${f.target.label}: ${moneyShort(f.amount, "USD")} · ${f.count} lần`}
            </title>
            <path
              d={`M${sx},${sy} Q${mx},${my} ${ex},${ey}`}
              fill="none"
              stroke={on ? "var(--foreground)" : "var(--muted-foreground)"}
              strokeOpacity={hover && !on ? 0.15 : on ? 0.9 : 0.55}
              strokeWidth={width(f.amount)}
              markerEnd="url(#flow-arrow)"
            />
            {(strong || on) && (
              <text
                x={(sx + 2 * mx + ex) / 4}
                y={(sy + 2 * my + ey) / 4}
                dy="-0.4em"
                textAnchor="middle"
                fontSize={11 * u}
                className="fill-muted-foreground tabular-nums"
                stroke="var(--background)"
                strokeWidth={3 * u}
                paintOrder="stroke"
              >
                {moneyShort(f.amount, "USD")}
              </text>
            )}
          </g>
        )
      })}
      {nodes.map((n) => (
        // biome-ignore lint/a11y/noStaticElementInteractions: hover only lights the lines; the panel lists every account
        <g
          key={n.id}
          onMouseEnter={() => setHover(n.id)}
          onMouseLeave={() => setHover(null)}
          opacity={
            hover &&
            hover !== n.id &&
            !flows.some((f) => lit(f) && (f.source === n || f.target === n))
              ? 0.35
              : 1
          }
        >
          <title>{n.title}</title>
          <circle
            cx={n.x}
            cy={n.y}
            r={radius(n)}
            fill={
              n.kind === "alert"
                ? tone(rank(n.score))
                : n.kind === "fold"
                  ? "var(--muted)"
                  : "var(--background)"
            }
            stroke={
              n.kind === "shared"
                ? "var(--foreground)"
                : n.kind === "fold"
                  ? "var(--border)"
                  : n.kind === "leaf"
                    ? "var(--muted-foreground)"
                    : "var(--background)"
            }
            strokeWidth={(n.kind === "shared" ? 2.5 : 1.5) * u}
          />
          {n.kind === "fold" ? (
            <text
              x={n.x}
              y={n.y}
              dy="0.35em"
              textAnchor="middle"
              fontSize={11 * u}
              className="fill-muted-foreground tabular-nums"
            >
              {n.label}
            </text>
          ) : (
            <text
              x={n.x}
              y={(n.y ?? 0) + radius(n) + 14 * u}
              textAnchor="middle"
              fontSize={(n.kind === "leaf" ? 10.5 : 12) * u}
              fontWeight={n.kind === "shared" ? 600 : 400}
              className={
                n.kind === "leaf" ? "fill-muted-foreground" : "fill-foreground"
              }
              stroke="var(--background)"
              strokeWidth={3 * u}
              paintOrder="stroke"
            >
              {n.label}
            </text>
          )}
        </g>
      ))}
    </svg>
  )
}
