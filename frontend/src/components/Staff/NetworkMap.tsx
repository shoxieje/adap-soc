import {
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type SimulationNodeDatum,
} from "d3-force"
import { polygonHull } from "d3-polygon"
import { Maximize2, Minus, Plus } from "lucide-react"
import { useEffect, useMemo, useRef, useState } from "react"

import type { Cluster } from "@/api/types"
import { ScoreDot } from "@/components/Staff/ScoreDot"
import { Button } from "@/components/ui/button"
import { moneyShort } from "@/lib/format"
import { useI18n } from "@/lib/i18n"
import { cn } from "@/lib/utils"

const ASPECT = 0.45 // the frame's height over its width

/** How strong a score is next to the others on screen, 0 (weakest) to 1 (strongest). */
export function ranker(scores: (number | null)[]) {
  const sorted = scores
    .filter((s): s is number => s !== null)
    .sort((a, b) => a - b)
  return (score: number | null) => {
    if (score === null || sorted.length < 2) return score === null ? 0 : 1
    let lo = 0
    while (lo < sorted.length && sorted[lo] < score) lo++
    return lo / (sorted.length - 1)
  }
}

/** One tone of red from pale (weakest on screen) to full (strongest). */
export const tone = (p: number, from = 22) =>
  `color-mix(in oklch, var(--outcome-red) ${Math.round(from + (100 - from) * p)}%, var(--background))`

interface Node extends SimulationNodeDatum {
  key: string // cluster:account
  id: string
  holder: string
  alert: boolean
  score: number | null
  threshold: number | null
  cluster: string
  currency: string
  // money with the cluster's other accounts, for the hover card
  inUsd: number
  inN: number
  outUsd: number
  outN: number
  partners: number
  // left of its cluster's centre: its label is drawn to its left, away from the cluster
  left: boolean
}
interface Link {
  source: Node
  target: Node
  amount: number // USD
  count: number
  weight: number // amount over the cluster's largest link, 0-1
}

/** Each account once per cluster: a counterparty that several clusters paid (a payroll, a
 * large merchant) is drawn as a leaf of each, never as a hub that drags them together. */
const nodeKey = (cluster: string, account: string) => `${cluster}:${account}`

/**
 * The layout graph tools use for a graph of many separate parts (Cytoscape's and Gephi's
 * "pack components"): each cluster gets its own force layout (d3-force: money pulls accounts
 * together, accounts push each other apart), then the clusters are packed side by side without
 * touching, strongest in the middle, so the riskiest part of the network is where the eye lands.
 */
function layout(clusters: Cluster[]) {
  const all: Node[] = []
  const links: Link[] = []
  const parts = clusters.map((c) => {
    const nodes: Node[] = c.nodes.map((node, i) => ({
      key: nodeKey(c.id, node.id),
      id: node.id,
      holder: node.holder,
      alert: node.role === "alert",
      score: node.score,
      threshold:
        c.alerts.find((a) => a.account_id === node.id)?.threshold ?? null,
      cluster: c.id,
      currency: c.currency ?? "USD",
      inUsd: 0,
      inN: 0,
      outUsd: 0,
      outN: 0,
      partners: 0,
      left: false,
      x: Math.cos(i * 2.4) * 6 * Math.sqrt(i),
      y: Math.sin(i * 2.4) * 6 * Math.sqrt(i),
    }))
    const byKey = new Map(nodes.map((n) => [n.key, n]))
    const largest = Math.max(1, ...c.edges.map((e) => e.amount_usd))
    const partnersOf = new Map<string, Set<string>>()
    const meet = (a: string, b: string) =>
      partnersOf.set(a, (partnersOf.get(a) ?? new Set()).add(b))
    const own = c.edges.flatMap((e) => {
      const source = byKey.get(nodeKey(c.id, e.source))
      const target = byKey.get(nodeKey(c.id, e.target))
      if (!source || !target) return []
      source.outUsd += e.amount_usd
      source.outN += e.count
      target.inUsd += e.amount_usd
      target.inN += e.count
      meet(source.key, target.key)
      meet(target.key, source.key)
      return [
        {
          source,
          target,
          amount: e.amount_usd,
          count: e.count,
          weight: Math.sqrt(e.amount_usd / largest),
        },
      ]
    })
    for (const n of nodes) n.partners = partnersOf.get(n.key)?.size ?? 0
    forceSimulation<Node>(nodes)
      .force("link", forceLink<Node, Link>(own).distance(16))
      .force("charge", forceManyBody<Node>().strength(-40))
      .force(
        "collide",
        forceCollide<Node>((d) => (d.alert ? 8 : 5)),
      )
      .force("x", forceX<Node>(0).strength(0.08))
      .force("y", forceY<Node>(0).strength(0.08))
      .stop()
      .tick(nodes.length > 1 ? 160 : 0)
    const r =
      Math.max(6, ...nodes.map((n) => Math.hypot(n.x ?? 0, n.y ?? 0))) + 10
    all.push(...nodes)
    links.push(...own)
    return { nodes, r }
  })
  // Pack: one disc per cluster, seeded on a spiral (strongest first), pushed apart until no
  // two overlap and pulled gently to the middle.
  const discs = parts.map((p, i) => ({
    ...p,
    x: Math.cos(i * 2.4) * 20 * Math.sqrt(i),
    y: Math.sin(i * 2.4) * 20 * Math.sqrt(i),
  })) as ((typeof parts)[number] & SimulationNodeDatum)[]
  forceSimulation(discs)
    .force(
      "collide",
      forceCollide<(typeof discs)[number]>((d) => d.r).iterations(3),
    )
    .force("x", forceX(0).strength(0.04))
    .force("y", forceY(0).strength(0.04 / ASPECT))
    .stop()
    .tick(clusters.length > 400 ? 200 : 300)
  for (const d of discs)
    for (const n of d.nodes) {
      n.left = (n.x ?? 0) < 0
      n.x = (n.x ?? 0) + (d.x ?? 0)
      n.y = (n.y ?? 0) + (d.y ?? 0)
    }
  return { nodes: all, links }
}

interface View {
  x: number
  y: number
  w: number
}

function bounds(
  points: { x?: number; y?: number }[],
  pad: number,
  min = 160,
): View {
  const xs = points.map((p) => p.x ?? 0)
  const ys = points.map((p) => p.y ?? 0)
  const [x0, x1] = [Math.min(...xs) - pad, Math.max(...xs) + pad]
  const [y0, y1] = [Math.min(...ys) - pad, Math.max(...ys) + pad]
  const w = Math.max(x1 - x0, (y1 - y0) / ASPECT, min)
  return { x: (x0 + x1) / 2 - w / 2, y: (y0 + y1) / 2 - (w * ASPECT) / 2, w }
}

/**
 * Every account with an open alert and every account it traded with, as one network. Alert
 * accounts are toned by score; the accounts they paid or were paid by are small hollow dots.
 * A cluster of two or more alert accounts is shaded behind its accounts. Hovering an account
 * shows what it sent and received and lights the accounts it traded with; a lit link carries an
 * arrow the way the money went and is wider for more money. Scroll to zoom, drag to move, click
 * an account or a shade to open its cluster.
 */
export function NetworkMap({
  clusters,
  selected,
  onSelect,
}: {
  clusters: Cluster[]
  selected: string | null
  onSelect: (id: string | null) => void
}) {
  const { tx } = useI18n()
  const { nodes, links } = useMemo(() => layout(clusters), [clusters])
  const rank = useMemo(
    () => ranker(clusters.flatMap((c) => c.alerts.map((a) => a.score))),
    [clusters],
  )
  const strength = useMemo(
    () => ranker(clusters.map((c) => c.score)),
    [clusters],
  )
  const byKey = useMemo(() => new Map(nodes.map((n) => [n.key, n])), [nodes])
  const hulls = useMemo(
    () =>
      // Shade only the strongest multi-account clusters: those are the sections to look at
      // first; the rest read as plain network.
      clusters
        .filter(
          (c) =>
            c.id === selected ||
            (c.alerts.length > 1 && strength(c.score) >= 0.7),
        )
        .map((c) => {
          const pts = c.nodes
            .map((x) => byKey.get(nodeKey(c.id, x.id)))
            .filter((p): p is Node => p !== undefined)
            .map((p) => [p.x ?? 0, p.y ?? 0] as [number, number])
          return {
            cluster: c,
            pts,
            hull: pts.length > 2 ? polygonHull(pts) : pts,
          }
        }),
    [clusters, byKey, strength, selected],
  )
  const fit = useMemo(() => bounds(nodes, 20), [nodes])
  const [view, setView] = useState<View>(fit)
  const current = useRef(view)
  current.current = view
  const frame = useRef(0)

  /** Moves the camera to `to`: a short ease-out, or a jump under reduced motion. */
  const glide = (to: View) => {
    cancelAnimationFrame(frame.current)
    const from = current.current
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches)
      return setView(to)
    const start = performance.now()
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / 320)
      const e = 1 - (1 - t) ** 3
      setView({
        x: from.x + (to.x - from.x) * e,
        y: from.y + (to.y - from.y) * e,
        w: from.w + (to.w - from.w) * e,
      })
      if (t < 1) frame.current = requestAnimationFrame(step)
    }
    frame.current = requestAnimationFrame(step)
  }

  // A cluster chosen after the map opened comes to the middle, large enough to read; the map
  // opens on the whole network, the chosen cluster lit.
  const members = useMemo(() => {
    const c = clusters.find((x) => x.id === selected)
    return c ? new Set(c.nodes.map((x) => nodeKey(c.id, x.id))) : null
  }, [clusters, selected])
  const target = useRef({ selected, fit })
  // biome-ignore lint/correctness/useExhaustiveDependencies: glide on a new target only
  useEffect(() => {
    if (target.current.selected === selected && target.current.fit === fit)
      return
    target.current = { selected, fit }
    if (!members) return glide(fit)
    const pts = [...members].flatMap((k) => byKey.get(k) ?? [])
    glide(bounds(pts, 30, 220))
  }, [selected, fit])
  useEffect(() => () => cancelAnimationFrame(frame.current), [])

  const svg = useRef<SVGSVGElement>(null)
  const wrap = useRef<HTMLDivElement>(null)
  // The press's target is read on the way down: pointer capture sends the release to the svg.
  const drag = useRef<{
    x: number
    y: number
    moved: boolean
    hit: string | null
  } | null>(null)
  // One screen pixel in map units, from the frame's drawn width.
  const [width, setWidth] = useState(900)
  useEffect(() => {
    const el = svg.current
    if (!el) return
    const watch = new ResizeObserver(([e]) =>
      setWidth(e.contentRect.width || 900),
    )
    watch.observe(el)
    return () => watch.disconnect()
  }, [])
  const h = view.w * ASPECT
  const unit = view.w / width
  // A small frame (the panel's one-cluster map) keeps its controls in a column of their own.
  const compact = width < 440
  // Dots keep about their screen size as the camera zooms, growing a little when close.
  const dot = Math.max(unit, 0.35) ** 0.85

  const zoom = (factor: number, cx = 0.5, cy = 0.5) =>
    setView((v) => {
      const w = Math.min(fit.w * 1.5, Math.max(60, v.w * factor))
      return {
        w,
        x: v.x + (v.w - w) * cx,
        y: v.y + (v.w - w) * ASPECT * cy,
      }
    })

  useEffect(() => {
    const el = svg.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      cancelAnimationFrame(frame.current)
      const box = el.getBoundingClientRect()
      zoom(
        Math.exp(e.deltaY * 0.0015),
        (e.clientX - box.left) / box.width,
        (e.clientY - box.top) / box.height,
      )
    }
    el.addEventListener("wheel", onWheel, { passive: false })
    return () => el.removeEventListener("wheel", onWheel)
  })

  // Hovering an account lights it and the accounts it traded with; the rest fade.
  const [hover, setHover] = useState<{
    key: string
    x: number
    y: number
  } | null>(null)
  const hovered = hover ? byKey.get(hover.key) : undefined
  const near = useMemo(() => {
    if (!hover || !hovered) return null // gone from the map since: no highlight
    const set = new Set([hover.key])
    for (const l of links)
      if (l.source.key === hover.key) set.add(l.target.key)
      else if (l.target.key === hover.key) set.add(l.source.key)
    return set
  }, [hover, hovered, links])
  const dim = (id: string) =>
    near ? !near.has(id) : members !== null && !members.has(id)
  const lit = (l: Link) =>
    near
      ? l.source.key === hover?.key || l.target.key === hover?.key
      : !!(members?.has(l.source.key) && members.has(l.target.key))
  const radius = (n: Node) => (n.alert ? 3.5 + 2.5 * rank(n.score) : 2) * dot
  // Each cluster's three strongest alert accounts: named whenever their cluster is chosen.
  const named = useMemo(
    () =>
      new Set(
        clusters.flatMap((c) =>
          [...new Set(c.alerts.map((a) => a.account_id))]
            .slice(0, 3)
            .map((id) => nodeKey(c.id, id)),
        ),
      ),
    [clusters],
  )
  // Labels only where they can be read: the hovered account; in the chosen cluster its
  // strongest accounts; the strongest alerts once zoomed in; every account once close.
  const close = unit < 0.12
  const labelled = (n: Node) =>
    hover?.key === n.key ||
    (members
      ? members.has(n.key) && (named.has(n.key) || close)
      : n.alert
        ? unit < 0.35 && rank(n.score) > 0.5
        : close)

  return (
    <div ref={wrap} className={cn("relative", compact && "pr-10")}>
      <svg
        ref={svg}
        viewBox={`${view.x} ${view.y} ${view.w} ${h}`}
        className="w-full touch-none select-none"
        style={{ aspectRatio: `1 / ${ASPECT}` }}
        role="img"
        aria-label={tx(
          "Network of accounts with alerts",
          "Mạng lưới tài khoản có cảnh báo",
        )}
        onPointerDown={(e) => {
          cancelAnimationFrame(frame.current)
          drag.current = {
            x: e.clientX,
            y: e.clientY,
            moved: false,
            hit:
              (e.target as Element)
                .closest("[data-cluster]")
                ?.getAttribute("data-cluster") ?? null,
          }
          e.currentTarget.setPointerCapture(e.pointerId)
        }}
        onPointerMove={(e) => {
          const d = drag.current
          if (!d) {
            const key =
              (e.target as Element)
                .closest("[data-node]")
                ?.getAttribute("data-node") ?? null
            const r = wrap.current?.getBoundingClientRect()
            setHover(
              key && r
                ? { key, x: e.clientX - r.left, y: e.clientY - r.top }
                : null,
            )
            return
          }
          setHover(null)
          const box = e.currentTarget.getBoundingClientRect()
          const dx = ((e.clientX - d.x) / box.width) * view.w
          const dy = ((e.clientY - d.y) / box.height) * h
          if (Math.abs(e.clientX - d.x) + Math.abs(e.clientY - d.y) > 3)
            d.moved = true
          d.x = e.clientX
          d.y = e.clientY
          setView((v) => ({ ...v, x: v.x - dx, y: v.y - dy }))
        }}
        onPointerLeave={() => setHover(null)}
        onPointerUp={() => {
          const d = drag.current
          drag.current = null
          if (d && !d.moved) onSelect(d.hit)
        }}
      >
        <defs>
          <marker
            id="flow-arrow"
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="4"
            markerHeight="4"
            orient="auto-start-reverse"
          >
            <path d="M0 1 L9 5 L0 9 z" fill="var(--foreground)" />
          </marker>
        </defs>
        <g>
          {hulls.map(({ cluster: c, hull }) =>
            hull && hull.length > 0 ? (
              <polygon
                key={c.id}
                data-cluster={c.id}
                points={hull.map((p) => p.join(",")).join(" ")}
                fill={tone(strength(c.score), 0)}
                stroke={tone(strength(c.score), 0)}
                strokeWidth={18}
                strokeLinejoin="round"
                opacity={selected === c.id ? 0.16 : selected ? 0.05 : 0.14}
                className="cursor-pointer transition-opacity duration-200"
              />
            ) : null,
          )}
        </g>
        <g>
          {links.map((l) => {
            const on = lit(l)
            // a lit link stops at the edge of the account it pays, with an arrow
            const [x1, y1, x2, y2] = [
              l.source.x ?? 0,
              l.source.y ?? 0,
              l.target.x ?? 0,
              l.target.y ?? 0,
            ]
            const len = Math.hypot(x2 - x1, y2 - y1) || 1
            const back = on ? radius(l.target) + 1.5 * dot : 0
            return (
              <line
                key={`${l.source.key}|${l.target.key}`}
                x1={x1}
                y1={y1}
                x2={x2 - ((x2 - x1) / len) * back}
                y2={y2 - ((y2 - y1) / len) * back}
                stroke={on ? "var(--foreground)" : "var(--muted-foreground)"}
                strokeOpacity={on ? 0.7 : members || near ? 0.08 : 0.35}
                strokeWidth={(on ? 0.8 + 2.2 * l.weight : 0.7) * dot}
                markerEnd={on ? "url(#flow-arrow)" : undefined}
              />
            )
          })}
        </g>
        <g>
          {nodes.map((n) => (
            <g
              key={n.key}
              data-cluster={n.cluster}
              data-node={n.key}
              className="cursor-pointer transition-opacity duration-200"
              opacity={dim(n.key) ? 0.2 : 1}
            >
              {/* a wider invisible ring, so a small dot is easy to point at */}
              <circle
                cx={n.x}
                cy={n.y}
                r={radius(n) + 3 * dot}
                fill="transparent"
              />
              {n.alert ? (
                <circle
                  cx={n.x}
                  cy={n.y}
                  r={radius(n)}
                  fill={tone(rank(n.score))}
                  stroke={
                    hover?.key === n.key
                      ? "var(--foreground)"
                      : "var(--background)"
                  }
                  strokeWidth={dot}
                />
              ) : (
                <circle
                  cx={n.x}
                  cy={n.y}
                  r={radius(n)}
                  fill="var(--background)"
                  stroke={
                    hover?.key === n.key
                      ? "var(--foreground)"
                      : "var(--muted-foreground)"
                  }
                  strokeWidth={0.8 * dot}
                />
              )}
              {labelled(n) && (
                <text
                  x={(n.x ?? 0) + (n.left ? -8 : 8) * dot}
                  y={n.y}
                  dy="0.35em"
                  textAnchor={n.left ? "end" : "start"}
                  fontSize={(n.alert ? 12 : 10.5) * unit}
                  className={
                    n.alert ? "fill-foreground" : "fill-muted-foreground"
                  }
                  stroke="var(--background)"
                  strokeWidth={3 * unit}
                  paintOrder="stroke"
                >
                  {n.holder}
                </text>
              )}
            </g>
          ))}
        </g>
      </svg>
      {hover && hovered && (
        <NodeCard
          node={hovered}
          x={hover.x}
          y={hover.y}
          width={wrap.current?.clientWidth ?? 0}
          height={wrap.current?.clientHeight ?? 0}
        />
      )}
      <div
        className={cn(
          "absolute flex gap-1",
          compact ? "top-1 right-1 flex-col" : "right-2 bottom-2",
        )}
      >
        <Button
          variant="outline"
          size="icon-sm"
          aria-label={tx("Zoom in", "Phóng to")}
          onClick={() => zoom(0.7)}
        >
          <Plus />
        </Button>
        <Button
          variant="outline"
          size="icon-sm"
          aria-label={tx("Zoom out", "Thu nhỏ")}
          onClick={() => zoom(1 / 0.7)}
        >
          <Minus />
        </Button>
        <Button
          variant="outline"
          size="icon-sm"
          aria-label={tx("Fit view", "Xem toàn bộ")}
          onClick={() => glide(fit)}
        >
          <Maximize2 />
        </Button>
      </div>
    </div>
  )
}

/** What an account did inside its cluster, beside the pointer. */
function NodeCard({
  node: n,
  x,
  y,
  width,
  height,
}: {
  node: Node
  x: number
  y: number
  width: number
  height: number
}) {
  const { tx } = useI18n()
  const W = 240
  // inside the frame: beside the pointer, flipped left near the right edge and up in the
  // lower half
  const left = Math.max(8, x + 16 + W > width ? x - 16 - W : x + 16)
  const place =
    y > height / 2
      ? { bottom: Math.max(8, height - y - 12) }
      : { top: Math.max(8, y - 12) }
  const money = (usd: number, count: number) =>
    count > 0
      ? `${moneyShort(usd, n.currency)} · ${tx(
          `${count} ${count === 1 ? "transaction" : "transactions"}`,
          `${count} giao dịch`,
        )}`
      : "–"
  return (
    <div
      className="pointer-events-none absolute z-10 flex flex-col gap-2 rounded-md border bg-popover px-3 py-2.5 text-popover-foreground shadow-md"
      style={{ left, width: W, ...place }}
    >
      <div className="flex flex-col">
        <span className="truncate text-sm font-medium">{n.holder}</span>
        <span className="truncate text-xs text-muted-foreground">{n.id}</span>
      </div>
      <div className="text-xs">
        {n.alert && n.score !== null ? (
          <span className="inline-flex items-center gap-2">
            <ScoreDot score={n.score} threshold={n.threshold ?? undefined} />
            <span className="text-muted-foreground">
              {tx("open alert", "cảnh báo mở")}
            </span>
          </span>
        ) : (
          <span className="text-muted-foreground">
            {tx("Counterparty", "Đối tác giao dịch")}
          </span>
        )}
      </div>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs tabular-nums">
        <dt className="text-muted-foreground">{tx("Received", "Nhận")}</dt>
        <dd>{money(n.inUsd, n.inN)}</dd>
        <dt className="text-muted-foreground">{tx("Sent", "Gửi")}</dt>
        <dd>{money(n.outUsd, n.outN)}</dd>
        <dt className="text-muted-foreground">
          {tx("Counterparties", "Đối tác")}
        </dt>
        <dd>{n.partners}</dd>
      </dl>
    </div>
  )
}
