import { useEffect, useRef } from "react"

import { tx, useI18n } from "@/lib/i18n"

/* The auth pages' side panel: the brand mark's dot grid, grown to fill the panel, telling the
 * product's story in one loop. Accounts light up as they are verified, money moves between
 * them, then five of them pass the same money round in a circle; the circle turns coral and
 * waits for a person.
 *
 * Every frame is a pure function of the wall clock: the cycle number seeds the random layout
 * and the phase inside the cycle places everything. Nothing is kept between frames, so leaving
 * log in for sign up (a new mount) or reloading picks up at exactly the same moment. */

const CYCLE = 14_000
const GAP = 26
const INK = "#151515"
const CORAL = "#ff5a5f"
const FLOW = ["#ff9d6c", "#6aa8ff", "#ff7eb6"]
const ACCOUNTS = 12
const LOOP = 5
const FLOWS = 9
/** Below this many px a side, the panel shows no story. */
const MIN = 240

/** What the step row under the panel names, by phase. */
const STEPS: [number, number][] = [
  [0, 0.27],
  [0.27, 0.56],
  [0.56, 1],
]

const clamp = (x: number) => Math.max(0, Math.min(1, x))
const ease = (x: number) => 1 - (1 - clamp(x)) ** 3
/** 0 → 1 while the phase goes from a to a + d. */
const span = (p: number, a: number, d: number) => clamp((p - a) / d)

function rng(seed: number) {
  let s = seed >>> 0
  return () => {
    s = (s + 0x6d2b79f5) >>> 0
    let t = s
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

type P = [number, number]

/** The cycle's cast: the accounts (the loop's five first) and the payments between them. */
function cast(n: number, w: number, h: number) {
  const r = rng(n * 7919 + 17)
  const cols = Math.floor(w / GAP)
  const rows = Math.floor(h / GAP)
  const ox = (w - (cols - 1) * GAP) / 2
  const oy = (h - (rows - 1) * GAP) / 2
  const snap = (x: number, y: number): P => [
    ox + Math.round((x - ox) / GAP) * GAP,
    oy + Math.round((y - oy) / GAP) * GAP,
  ]
  const taken = new Set<string>()
  const put = (p: P) => {
    const k = `${p[0]},${p[1]}`
    if (taken.has(k)) return false
    taken.add(k)
    return true
  }

  // the loop: a ring of five around a point in the lower half, clear of the headline
  const R = Math.min(w, h) * 0.16
  const c: P = [w * (0.35 + r() * 0.3), h * (0.56 + r() * 0.14)]
  const turn = r() * Math.PI * 2
  const nodes: P[] = []
  for (let i = 0; i < LOOP; i++) {
    const a = turn + (i / LOOP) * Math.PI * 2 + (r() - 0.5) * 0.35
    const p = snap(c[0] + Math.cos(a) * R, c[1] + Math.sin(a) * R)
    put(p)
    nodes.push(p)
  }
  // a free spot clear of the loop; on a grid too small for that, after enough tries, any spot
  for (let tries = 0; nodes.length < ACCOUNTS; tries++) {
    const p = snap(w * (0.08 + r() * 0.84), h * (0.3 + r() * 0.62))
    const near = Math.hypot(p[0] - c[0], p[1] - c[1]) < R * 1.5
    if (tries > 400 || (!near && put(p))) nodes.push(p)
  }
  // light the accounts in a shuffled order, so the loop is not obvious early
  const order = nodes.map((_, i) => i)
  for (let i = order.length - 1; i > 0; i--) {
    const j = Math.floor(r() * (i + 1))
    ;[order[i], order[j]] = [order[j], order[i]]
  }
  const lit = new Array<number>(ACCOUNTS)
  order.forEach((node, k) => {
    lit[node] = 0.03 + k * 0.02
  })
  const flows = Array.from({ length: FLOWS }, (_, i) => {
    const a = Math.floor(r() * ACCOUNTS)
    let b = Math.floor(r() * (ACCOUNTS - 1))
    if (b >= a) b++
    return {
      a,
      b,
      at: 0.27 + i * 0.031 + r() * 0.015,
      bend: (r() < 0.5 ? -1 : 1) * (0.12 + r() * 0.14),
      hue: FLOW[i % FLOW.length],
    }
  })
  return { cols, rows, ox, oy, c, R, nodes, lit, flows }
}

/** A point on the bent line from a to b, t in [0, 1]. */
function along(a: P, b: P, bend: number, t: number): P {
  const mx = (a[0] + b[0]) / 2 - (b[1] - a[1]) * bend
  const my = (a[1] + b[1]) / 2 + (b[0] - a[0]) * bend
  const u = 1 - t
  return [
    u * u * a[0] + 2 * u * t * mx + t * t * b[0],
    u * u * a[1] + 2 * u * t * my + t * t * b[1],
  ]
}

/** The line from a to b drawn from t0 to t1, fading toward t0 when trail is set. */
function stroke(
  ctx: CanvasRenderingContext2D,
  a: P,
  b: P,
  bend: number,
  t0: number,
  t1: number,
  colour: string,
  width: number,
  alpha: number,
  trail: boolean,
) {
  const N = 18
  ctx.strokeStyle = colour
  ctx.lineWidth = width
  ctx.lineCap = "round"
  let prev = along(a, b, bend, t0)
  for (let i = 1; i <= N; i++) {
    const t = t0 + ((t1 - t0) * i) / N
    const p = along(a, b, bend, t)
    ctx.globalAlpha = alpha * (trail ? i / N : 1)
    ctx.beginPath()
    ctx.moveTo(prev[0], prev[1])
    ctx.lineTo(p[0], p[1])
    ctx.stroke()
    prev = p
  }
  ctx.globalAlpha = 1
}

function frame(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  now: number,
) {
  const n = Math.floor(now / CYCLE)
  const p = (now % CYCLE) / CYCLE
  const k = cast(n, w, h)
  // everything the cycle made fades out at its end, so the next one starts on a bare grid
  const fade = 1 - span(p, 0.9, 0.1)
  ctx.clearRect(0, 0, w, h)

  // the grid, breathing in a slow diagonal wave
  ctx.fillStyle = "#9a9a96"
  for (let i = 0; i < k.cols; i++) {
    for (let j = 0; j < k.rows; j++) {
      const x = k.ox + i * GAP
      const y = k.oy + j * GAP
      const wave = Math.sin(x * 0.012 + y * 0.009 - now * 0.0007)
      ctx.globalAlpha = 0.2 + 0.12 * wave
      ctx.beginPath()
      ctx.arc(x, y, 1.6, 0, Math.PI * 2)
      ctx.fill()
    }
  }
  ctx.globalAlpha = 1

  // payments: a comet while in flight, a faint line once it has landed
  for (const f of k.flows) {
    const a = k.nodes[f.a]
    const b = k.nodes[f.b]
    const t = span(p, f.at, 0.08)
    if (t <= 0) continue
    if (t < 1) {
      stroke(
        ctx,
        a,
        b,
        f.bend,
        Math.max(0, t - 0.35),
        t,
        f.hue,
        2.4,
        0.95,
        true,
      )
      const head = along(a, b, f.bend, t)
      ctx.fillStyle = f.hue
      ctx.beginPath()
      ctx.arc(head[0], head[1], 3.2, 0, Math.PI * 2)
      ctx.fill()
    }
    const rest = ease(span(p, f.at + 0.06, 0.05)) * 0.22 * fade
    if (rest > 0) stroke(ctx, a, b, f.bend, 0, 1, f.hue, 1.4, rest, false)
  }

  // the loop: the same money round the five, edge after edge, then a ring around them
  const LOOP_AT = 0.57
  const EDGE = 0.036
  for (let i = 0; i < LOOP; i++) {
    const a = k.nodes[i]
    const b = k.nodes[(i + 1) % LOOP]
    const t = span(p, LOOP_AT + i * EDGE, EDGE)
    if (t <= 0) continue
    stroke(ctx, a, b, 0.08, 0, ease(t), CORAL, 2.2, 0.9 * fade, false)
    if (t < 1) {
      const head = along(a, b, 0.08, ease(t))
      ctx.fillStyle = CORAL
      ctx.beginPath()
      ctx.arc(head[0], head[1], 3.6, 0, Math.PI * 2)
      ctx.fill()
    }
  }
  const caught = ease(span(p, LOOP_AT + LOOP * EDGE, 0.06))
  if (caught > 0) {
    const r = k.R + 22 + (1 - caught) * 30
    ctx.save()
    ctx.globalAlpha = caught * fade
    ctx.strokeStyle = CORAL
    ctx.lineWidth = 1.5
    ctx.setLineDash([5, 7])
    ctx.lineDashOffset = -now * 0.012
    ctx.beginPath()
    ctx.arc(k.c[0], k.c[1], r, 0, Math.PI * 2)
    ctx.stroke()
    ctx.restore()

    // the tag: the system stops here and a person decides
    const tag = ease(span(p, LOOP_AT + LOOP * EDGE + 0.02, 0.05)) * fade
    if (tag > 0) {
      const text = tx("Awaiting review", "Chờ người duyệt")
      ctx.font = "500 12px 'Inter Variable', Inter, system-ui, sans-serif"
      const tw = ctx.measureText(text).width
      const x = Math.max(8, Math.min(k.c[0] + r * 0.72, w - tw - 44))
      const y = Math.max(22, k.c[1] - r * 0.72 - 6) + (1 - tag) * 8
      ctx.globalAlpha = tag
      ctx.shadowColor = "rgb(0 0 0 / 10%)"
      ctx.shadowBlur = 16
      ctx.shadowOffsetY = 4
      ctx.fillStyle = "#fff"
      ctx.beginPath()
      ctx.roundRect(x, y - 14, tw + 32, 28, 14)
      ctx.fill()
      ctx.shadowColor = "transparent"
      ctx.fillStyle = CORAL
      ctx.beginPath()
      ctx.arc(x + 13, y, 3.5, 0, Math.PI * 2)
      ctx.fill()
      ctx.fillStyle = INK
      ctx.textBaseline = "middle"
      ctx.fillText(text, x + 23, y + 0.5)
      ctx.globalAlpha = 1
    }
  }

  // the accounts: a ring as each is verified, then a dot that stays; the loop's turn coral
  for (let i = 0; i < ACCOUNTS; i++) {
    const [x, y] = k.nodes[i]
    const t = span(p, k.lit[i], 0.06)
    if (t <= 0) continue
    if (t < 1) {
      ctx.globalAlpha = (1 - t) * 0.6
      ctx.strokeStyle = INK
      ctx.lineWidth = 1.2
      ctx.beginPath()
      ctx.arc(x, y, 4 + ease(t) * 14, 0, Math.PI * 2)
      ctx.stroke()
    }
    const inLoop = i < LOOP && p >= LOOP_AT + i * EDGE
    ctx.globalAlpha = fade
    ctx.fillStyle = inLoop ? CORAL : INK
    if (inLoop) {
      ctx.globalAlpha = 0.18 * fade
      ctx.beginPath()
      ctx.arc(x, y, 10, 0, Math.PI * 2)
      ctx.fill()
      ctx.globalAlpha = fade
    }
    ctx.beginPath()
    ctx.arc(x, y, 1.6 + ease(t) * 2.8, 0, Math.PI * 2)
    ctx.fill()
  }
  ctx.globalAlpha = 1
  return p
}

export function AuthField() {
  const { tx: txc } = useI18n()
  const canvas = useRef<HTMLCanvasElement>(null)
  const steps = useRef<HTMLOListElement>(null)

  useEffect(() => {
    const cv = canvas.current
    const ctx = cv?.getContext("2d")
    if (!cv || !ctx) return
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)")
    let w = 0
    let h = 0
    let raf = 0

    const paint = () => {
      // too small a panel to tell the story in: leave it to the colour field
      if (w < MIN || h < MIN) {
        ctx.clearRect(0, 0, w, h)
        return
      }
      // reduced motion: one still frame with the loop caught
      const now = reduce.matches ? CYCLE * 0.86 : Date.now()
      const p = frame(ctx, w, h, now)
      steps.current?.querySelectorAll("li").forEach((li, i) => {
        const [a, b] = STEPS[i]
        li.dataset.on = String(p >= a && p < b)
      })
    }
    const fit = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2)
      w = cv.clientWidth
      h = cv.clientHeight
      cv.width = Math.round(w * dpr)
      cv.height = Math.round(h * dpr)
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      paint()
    }
    const loop = () => {
      raf = requestAnimationFrame(loop)
      if (!document.hidden) paint()
    }
    // the loop runs only while motion is allowed; the setting can change while the page is open
    const start = () => {
      cancelAnimationFrame(raf)
      raf = reduce.matches ? 0 : requestAnimationFrame(loop)
      paint()
    }
    const ro = new ResizeObserver(fit)
    ro.observe(cv)
    reduce.addEventListener("change", start)
    fit()
    start()
    return () => {
      cancelAnimationFrame(raf)
      ro.disconnect()
      reduce.removeEventListener("change", start)
    }
  }, [])

  return (
    <>
      <canvas ref={canvas} className="absolute inset-0 size-full" />
      <ol
        ref={steps}
        className="absolute bottom-10 left-12 flex gap-6 text-sm font-medium text-[#151515]/35 [&>li]:transition-colors [&>li]:duration-500 [&>li[data-on=true]]:text-[#151515]"
      >
        <li>{txc("Verify", "Xác minh")}</li>
        <li>{txc("AML", "Dòng tiền")}</li>
        <li>{txc("Review", "Người duyệt")}</li>
      </ol>
    </>
  )
}
