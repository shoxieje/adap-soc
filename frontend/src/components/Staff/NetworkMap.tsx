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
import { Button } from "@/components/ui/button"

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
  cluster: string
}
interface Link {
  source: Node
  target: Node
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
    const nodes = c.nodes.map((node, i) => ({
      key: nodeKey(c.id, node.id),
      id: node.id,
      holder: node.holder,
      alert: node.role === "alert",
      score: node.score,
      cluster: c.id,
      x: Math.cos(i * 2.4) * 6 * Math.sqrt(i),
      y: Math.sin(i * 2.4) * 6 * Math.sqrt(i),
    }))
    const byKey = new Map(nodes.map((n) => [n.key, n]))
    const own = c.edges.flatMap((e) => {
      const source = byKey.get(nodeKey(c.id, e.source))
      const target = byKey.get(nodeKey(c.id, e.target))
      return source && target ? [{ source, target }] : []
    })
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
 * A cluster of two or more alert accounts is shaded behind its accounts. Scroll to zoom, drag
 * to move, click an account or a shade to open its cluster.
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

  // A chosen cluster comes to the middle, large enough to read; none chosen shows them all.
  const members = useMemo(() => {
    const c = clusters.find((x) => x.id === selected)
    return c ? new Set(c.nodes.map((x) => nodeKey(c.id, x.id))) : null
  }, [clusters, selected])
  // biome-ignore lint/correctness/useExhaustiveDependencies: glide on a new target only
  useEffect(() => {
    if (!members) return glide(fit)
    const pts = [...members].flatMap((k) => byKey.get(k) ?? [])
    glide(bounds(pts, 30, 220))
  }, [selected, fit])
  useEffect(() => () => cancelAnimationFrame(frame.current), [])

  const svg = useRef<SVGSVGElement>(null)
  // The press's target is read on the way down: pointer capture sends the release to the svg.
  const drag = useRef<{
    x: number
    y: number
    moved: boolean
    hit: string | null
  } | null>(null)
  const h = view.w * ASPECT
  const unit = view.w / 900 // one screen pixel, roughly, at the frame's usual width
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

  const dim = (id: string) => members !== null && !members.has(id)
  // Labels only where they can be read: the chosen cluster, or the strongest when zoomed in.
  const labelled = (n: Node) =>
    n.alert &&
    (members ? members.has(n.key) : unit < 0.35 && rank(n.score) > 0.5)

  return (
    <div className="relative">
      <svg
        ref={svg}
        viewBox={`${view.x} ${view.y} ${view.w} ${h}`}
        className="w-full touch-none select-none"
        style={{ aspectRatio: `1 / ${ASPECT}` }}
        role="img"
        aria-label="Mạng lưới tài khoản có cảnh báo"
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
          if (!d) return
          const box = e.currentTarget.getBoundingClientRect()
          const dx = ((e.clientX - d.x) / box.width) * view.w
          const dy = ((e.clientY - d.y) / box.height) * h
          if (Math.abs(e.clientX - d.x) + Math.abs(e.clientY - d.y) > 3)
            d.moved = true
          d.x = e.clientX
          d.y = e.clientY
          setView((v) => ({ ...v, x: v.x - dx, y: v.y - dy }))
        }}
        onPointerUp={() => {
          const d = drag.current
          drag.current = null
          if (d && !d.moved) onSelect(d.hit)
        }}
      >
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
            const on = members?.has(l.source.key) && members.has(l.target.key)
            return (
              <line
                key={`${l.source.key}|${l.target.key}`}
                x1={l.source.x}
                y1={l.source.y}
                x2={l.target.x}
                y2={l.target.y}
                stroke={on ? "var(--foreground)" : "var(--muted-foreground)"}
                strokeOpacity={on ? 0.6 : members ? 0.08 : 0.35}
                strokeWidth={(on ? 1.4 : 0.7) * dot}
              />
            )
          })}
        </g>
        <g>
          {nodes.map((n) => (
            <g
              key={n.key}
              data-cluster={n.cluster}
              className="cursor-pointer transition-opacity duration-200"
              opacity={dim(n.key) ? 0.2 : 1}
            >
              <title>{n.holder}</title>
              {n.alert ? (
                <circle
                  cx={n.x}
                  cy={n.y}
                  r={(3.5 + 2.5 * rank(n.score)) * dot}
                  fill={tone(rank(n.score))}
                  stroke="var(--background)"
                  strokeWidth={dot}
                />
              ) : (
                <circle
                  cx={n.x}
                  cy={n.y}
                  r={2 * dot}
                  fill="var(--background)"
                  stroke="var(--muted-foreground)"
                  strokeWidth={0.8 * dot}
                />
              )}
              {labelled(n) && (
                <text
                  x={(n.x ?? 0) + 8 * dot}
                  y={n.y}
                  dy="0.35em"
                  fontSize={12 * unit}
                  className="fill-foreground"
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
      <div className="absolute right-2 bottom-2 flex gap-1">
        <Button
          variant="outline"
          size="icon-sm"
          aria-label="Phóng to"
          onClick={() => zoom(0.7)}
        >
          <Plus />
        </Button>
        <Button
          variant="outline"
          size="icon-sm"
          aria-label="Thu nhỏ"
          onClick={() => zoom(1 / 0.7)}
        >
          <Minus />
        </Button>
        <Button
          variant="outline"
          size="icon-sm"
          aria-label="Xem toàn bộ"
          onClick={() => glide(fit)}
        >
          <Maximize2 />
        </Button>
      </div>
    </div>
  )
}
