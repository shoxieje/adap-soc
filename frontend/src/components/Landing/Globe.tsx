import { type RefObject, useEffect, useRef } from "react"

import { tx } from "@/lib/i18n"

import { DETAIL, type LandGrid, WORLD } from "./landMask"

/* A dotted globe, drawn on a canvas: land as dots, money as arcs. What it shows follows the
 * film's scene (written into `scene` by the page): payments around the world, new accounts
 * lighting up across Vietnam, money moving between them, then five of them passing the same
 * money round in a loop. */

export type Scene = "hello" | "one" | "all" | "net" | "loop" | "decide" | "end"

const D = Math.PI / 180
type LatLon = [number, number]
type Vec = [number, number, number]
type Pt = [number, number, number]

const vec = ([lat, lon]: LatLon): Vec => [
  Math.cos(lat * D) * Math.cos(lon * D),
  Math.cos(lat * D) * Math.sin(lon * D),
  Math.sin(lat * D),
]

/* Cities the opening's payments fly between. */
const WORLD_CITIES: Vec[] = (
  [
    [10.8, 106.7],
    [21.0, 105.8],
    [1.35, 103.8],
    [13.75, 100.5],
    [22.3, 114.2],
    [37.57, 126.98],
    [35.68, 139.7],
    [25.03, 121.5],
    [14.6, 121.0],
    [-6.2, 106.8],
    [3.14, 101.7],
    [-33.87, 151.2],
    [25.2, 55.3],
    [28.6, 77.2],
    [31.2, 121.5],
    [39.9, 116.4],
    [19.1, 72.9],
    [55.75, 37.6],
    [48.86, 2.35],
    [51.5, -0.1],
    [41.0, 29.0],
    [30.0, 31.2],
    [-1.3, 36.8],
    [-31.95, 115.9],
    [40.7, -74.0],
    [37.77, -122.4],
  ] as LatLon[]
).map(vec)

/* New accounts across Vietnam; two of them wait for a person. The money later moves between
 * these, and five of them make the loop. */
const PINS: Vec[] = (
  [
    [22.4, 104.0],
    [21.0, 105.8],
    [20.9, 107.1],
    [20.4, 106.3],
    [19.8, 105.7],
    [18.7, 105.6],
    [18.3, 106.0],
    [17.4, 106.6],
    [16.45, 107.6],
    [16.05, 108.2],
    [15.1, 108.8],
    [13.8, 109.2],
    [12.25, 109.2],
    [11.9, 108.45],
    [11.0, 107.6],
    [10.8, 106.7],
    [10.95, 106.85],
    [10.35, 106.35],
    [10.03, 105.78],
    [9.6, 105.97],
    [9.18, 105.15],
    [10.4, 104.5],
    [21.6, 105.2],
    [22.0, 106.7],
    [12.7, 108.05],
    [14.35, 108.0],
  ] as LatLon[]
).map(vec)
const HARD = new Set([7, 19])
/* Hà Nội, Đà Nẵng, Nha Trang, TP.HCM, Cần Thơ. */
const RING = [1, 9, 12, 15, 18]

/* Vietnam's islands and archipelagos, smaller than any grid cell, drawn as land. */
const ISLANDS: LatLon[] = [
  // Quần đảo Hoàng Sa
  [16.53, 111.6],
  [16.83, 112.33],
  [16.45, 111.78],
  [16.67, 112.72],
  [15.78, 111.2],
  [16.97, 112.27],
  [16.25, 112.05],
  // Quần đảo Trường Sa
  [10.38, 114.36],
  [8.65, 111.92],
  [11.08, 114.28],
  [10.18, 114.25],
  [9.9, 114.32],
  [10.7, 114.45],
  [11.43, 114.33],
  [8.85, 112.8],
  [9.6, 112.9],
  [10.9, 115.8],
  [7.9, 113.8],
  [11.05, 115.0],
  [9.3, 113.6],
  // near the coast: Phú Quốc, Côn Đảo, Bạch Long Vĩ, Lý Sơn, Cát Bà, Phú Quý
  [10.2, 104.0],
  [8.68, 106.6],
  [20.13, 107.73],
  [15.38, 109.12],
  [20.8, 107.0],
  [10.52, 108.94],
]

const SAYS: readonly [en: string, vi: string][] = [
  ["Monthly salary · 15M VND", "Lương tháng · 15 triệu"],
  ["Electricity bill · 640K VND", "Tiền điện · 640 nghìn"],
  ["Tuition · 8M VND", "Học phí · 8 triệu"],
  ["Rent · 6M VND", "Tiền thuê nhà · 6 triệu"],
  ["Savings deposit · 10M VND", "Gửi tiết kiệm · 10 triệu"],
  ["Order payment · 1.2M VND", "Thanh toán đơn hàng · 1,2 triệu"],
  ["Refund · 350K VND", "Hoàn tiền · 350 nghìn"],
  ["Water bill · 180K VND", "Tiền nước · 180 nghìn"],
]
const AMOUNTS: readonly [en: string, vi: string][] = [
  ["640K VND", "640 nghìn"],
  ["1.5M VND", "1,5 triệu"],
  ["3.2M VND", "3,2 triệu"],
  ["8M VND", "8 triệu"],
  ["12M VND", "12 triệu"],
  ["450K VND", "450 nghìn"],
]

const ORANGE = "232,89,12"
const GREEN = "31,157,85"
/* Each payment flies in its own pair of colours, from where it leaves to where it lands. */
const HUES: [string, string][] = [
  ["255,122,69", "255,79,154"],
  ["59,130,246", "139,92,246"],
  ["20,184,166", "59,130,246"],
  ["245,165,36", "255,107,74"],
  ["139,92,246", "255,79,154"],
  ["20,184,166", "132,204,22"],
]
const LOOP: [string, string] = ["255,107,74", "255,79,154"]

type Cam = {
  cx: number
  cy: number
  r: number
  lon: number
  lat: number
  a: number
}

/** Where the camera wants to be for a scene: centre in screen fractions, radius in px. */
function target(scene: Scene, w: number, h: number, drift: number): Cam {
  const narrow = w < 720
  const spin = 100 + drift
  switch (scene) {
    case "hello":
    case "end":
    case "one":
      return narrow
        ? { cx: 0.5, cy: 1.02, r: w * 0.95, lon: spin, lat: 12, a: 1 }
        : {
            cx: 0.77,
            cy: 0.56,
            r: Math.min(h * 0.64, w * 0.36),
            lon: spin,
            lat: 12,
            a: scene === "one" ? 0.12 : 1,
          }
    case "all":
      return {
        cx: 0.5,
        cy: 0.5,
        r: h * (narrow ? 2.1 : 2.2),
        lon: narrow ? 106.4 : 107.5,
        lat: 15.8,
        a: 1,
      }
    case "net":
      return {
        cx: 0.5,
        cy: 0.48,
        r: h * (narrow ? 1.8 : 1.9),
        lon: narrow ? 106.8 : 108,
        lat: 15.6,
        a: 1,
      }
    case "loop":
      return {
        cx: narrow ? 0.5 : 0.44,
        cy: narrow ? 0.5 : 0.48,
        r: h * 2.0,
        lon: 107,
        lat: 15.6,
        a: 1,
      }
    case "decide":
      return narrow
        ? { cx: 0.5, cy: 0.3, r: h * 1.25, lon: 107, lat: 15.6, a: 1 }
        : { cx: 0.3, cy: 0.5, r: h * 1.8, lon: 107, lat: 15.6, a: 1 }
  }
}

function cells(g: LandGrid) {
  const bits = Uint8Array.from(atob(g.bits), (c) => c.charCodeAt(0))
  return (lat: number, lon: number) => {
    const r = Math.floor((g.north - lat) / g.step)
    const c = Math.floor((lon - g.west) / g.step)
    if (r < 0 || c < 0 || r >= g.rows || c >= g.cols) return false
    const i = r * g.cols + c
    return ((bits[i >> 3] >> (i & 7)) & 1) === 1
  }
}

/** Land dots as unit vectors, about evenly spaced, in three sets: the world at 1°, Vietnam at
 * 1° (faded out on zoom) and Vietnam with its islands at 0.2° (faded in). */
function landDots() {
  const world = cells(WORLD)
  const detail = cells(DETAIL)
  const far: number[] = []
  const farIn: number[] = []
  const near: number[] = []
  for (let lat = -56; lat <= 78; lat += 1) {
    const step = 1 / Math.max(Math.cos(lat * D), 0.25)
    for (let lon = -180; lon < 180; lon += step)
      if (world(lat, lon))
        (detail(lat, lon) ? farIn : far).push(...vec([lat, lon]))
  }
  const s = DETAIL.step
  for (
    let lat = DETAIL.north - s / 2;
    lat > DETAIL.north - DETAIL.rows * s;
    lat -= s
  )
    for (
      let lon = DETAIL.west + s / 2;
      lon < DETAIL.west + DETAIL.cols * s;
      lon += s
    )
      if (detail(lat, lon)) near.push(...vec([lat, lon]))
  for (const [lat, lon] of ISLANDS) {
    farIn.push(...vec([lat, lon]))
    for (const [dy, dx] of [
      [0, 0],
      [0.09, 0.05],
      [-0.06, 0.09],
    ])
      near.push(...vec([lat + dy, lon + dx]))
  }
  return [far, farIn, near].map((a) => new Float32Array(a))
}

/** Points along the great circle from a to b, lifted off the surface in the middle. */
function greatCircle(va: Vec, vb: Vec, n = 40) {
  const ang = Math.acos(
    Math.min(1, Math.max(-1, va[0] * vb[0] + va[1] * vb[1] + va[2] * vb[2])),
  )
  const lift = Math.min(0.45, 0.08 + ang * 0.35)
  const s = Math.sin(ang) || 1
  const pts: [Vec, number][] = []
  for (let i = 0; i <= n; i++) {
    const t = i / n
    const ka = Math.sin((1 - t) * ang) / s
    const kb = Math.sin(t * ang) / s
    pts.push([
      [
        va[0] * ka + vb[0] * kb,
        va[1] * ka + vb[1] * kb,
        va[2] * ka + vb[2] * kb,
      ],
      1 + Math.sin(Math.PI * t) * lift,
    ])
  }
  return pts
}

/** A short hop between two screen points, bowed to one side. */
function bow(p: Pt, q: Pt, k: number, n = 28): Pt[] {
  const mx = (p[0] + q[0]) / 2 - (q[1] - p[1]) * k
  const my = (p[1] + q[1]) / 2 + (q[0] - p[0]) * k
  const out: Pt[] = []
  for (let i = 0; i <= n; i++) {
    const t = i / n
    const u = 1 - t
    out.push([
      u * u * p[0] + 2 * u * t * mx + t * t * q[0],
      u * u * p[1] + 2 * u * t * my + t * t * q[1],
      Math.min(p[2], q[2]),
    ])
  }
  return out
}

type Arc = {
  from: Vec
  to: Vec
  far: boolean
  born: number
  label: string
  hue: [string, string]
  /** Where its label sits once it lands, or null when that spot was taken. */
  box?: [number, number, number, number] | null
}

export function Globe({
  scene,
  host,
}: {
  scene: RefObject<Scene>
  host: RefObject<HTMLElement | null>
}) {
  const canvas = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const cv = canvas.current
    const ctx = cv?.getContext("2d")
    // The land moves only when the camera does: it is drawn into its own layer, again only
    // when the camera has moved, in a few alpha bands (one fill each).
    const layer = document.createElement("canvas")
    const lctx = layer.getContext("2d")
    if (!cv || !ctx || !lctx) return
    const [far, farIn, near] = landDots()
    const BANDS = 5

    let w = 0
    let h = 0
    let dpr = 1
    let drawn = ""
    const fit = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2)
      w = cv.clientWidth
      h = cv.clientHeight
      for (const c of [cv, layer]) {
        c.width = Math.round(w * dpr)
        c.height = Math.round(h * dpr)
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      lctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      drawn = ""
    }
    fit()
    const ro = new ResizeObserver(fit)
    ro.observe(cv)

    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    const widths = new Map<string, number>()
    let drift = 0
    let cam: Cam = target("hello", w, h, 0)
    let last = performance.now()
    let shown: Scene = "hello"
    let since = last
    let arcs: Arc[] = []
    let nextArc = last + 300
    let said = 0
    let flagAt = ""
    let raf = 0

    const draw = (now: number) => {
      raf = requestAnimationFrame(draw)
      const dt = Math.min(0.05, (now - last) / 1000)
      last = now
      const box = host.current?.getBoundingClientRect()
      // nothing to draw while hidden, off screen, or laid out at no size (a hidden panel)
      if (!w || !h || document.hidden) return
      if (box && (box.bottom < 0 || box.top > window.innerHeight)) return

      const sc = scene.current ?? "hello"
      if (sc !== shown) {
        shown = sc
        since = now
      }
      const age = (now - since) / 1000
      const narrow = w < 720
      const calm = sc === "hello" || sc === "end" || sc === "one"
      if (calm && !still) drift += dt * 4
      const tg = target(sc, w, h, drift)
      if (!calm) drift = tg.lon - 100
      // reduced motion: the camera jumps to each scene instead of flying
      const k = still ? 1 : 1 - Math.exp(-dt * 3.2)
      let dl = ((tg.lon - cam.lon + 540) % 360) - 180
      if (Math.abs(dl) < 1e-4) dl = 0
      cam = {
        cx: cam.cx + (tg.cx - cam.cx) * k,
        cy: cam.cy + (tg.cy - cam.cy) * k,
        r: cam.r + (tg.r - cam.r) * k,
        lon: cam.lon + dl * k,
        lat: cam.lat + (tg.lat - cam.lat) * k,
        a: cam.a + (tg.a - cam.a) * k,
      }

      const cx = cam.cx * w
      const cy = cam.cy * h
      const R = cam.r
      const sl = Math.sin(cam.lon * D)
      const cl = Math.cos(cam.lon * D)
      const sp = Math.sin(cam.lat * D)
      const cp = Math.cos(cam.lat * D)
      // the camera's axes: right, up, toward us
      const rx = -sl
      const ry = cl
      const ux = -sp * cl
      const uy = -sp * sl
      const uz = cp
      const fx = cp * cl
      const fy = cp * sl
      const fz = sp
      const proj = (v: Vec, alt = 1): Pt => [
        cx + R * alt * (v[0] * rx + v[1] * ry),
        cy - R * alt * (v[0] * ux + v[1] * uy + v[2] * uz),
        v[0] * fx + v[1] * fy + v[2] * fz,
      ]
      // how far in we are: the fine dots of Vietnam take over from the world's
      const zoom = Math.min(1, Math.max(0, (R / h - 1.1) / 0.6))

      ctx.clearRect(0, 0, w, h)
      ctx.globalAlpha = cam.a

      // the sphere: a faint body and rim so the dots sit on something round
      const g = ctx.createRadialGradient(
        cx - R * 0.3,
        cy - R * 0.35,
        R * 0.1,
        cx,
        cy,
        R,
      )
      g.addColorStop(0, "rgba(255,255,255,0)")
      g.addColorStop(0.55, "rgba(255,214,226,0.16)")
      g.addColorStop(0.85, "rgba(196,214,255,0.32)")
      g.addColorStop(1, "rgba(160,190,255,0.42)")
      ctx.fillStyle = g
      ctx.beginPath()
      ctx.arc(cx, cy, R, 0, Math.PI * 2)
      ctx.fill()
      ctx.strokeStyle = "rgba(120,150,255,0.18)"
      ctx.lineWidth = 1
      ctx.stroke()

      // land
      const key = `${cx.toFixed(1)},${cy.toFixed(1)},${R.toFixed(1)},${cam.lon.toFixed(3)},${cam.lat.toFixed(3)},${w},${h}`
      if (key !== drawn) {
        drawn = key
        lctx.clearRect(0, 0, w, h)
        const sets: [Float32Array, number, number][] = [
          [far, 1, Math.max(0.5, Math.min(1.3, R * 0.0017))],
          [farIn, 1 - zoom, Math.max(0.5, Math.min(1.3, R * 0.0017))],
          [near, zoom, Math.max(0.6, Math.min(1.5, R * 0.2 * D * 0.24))],
        ]
        for (const [dots, alpha, rad] of sets) {
          if (alpha <= 0.01) continue
          lctx.fillStyle = dots === near ? "#3f3f3c" : "#5f5f5b"
          const paths = Array.from({ length: BANDS }, () => new Path2D())
          for (let i = 0; i < dots.length; i += 3) {
            const vx = dots[i]
            const vy = dots[i + 1]
            const vz = dots[i + 2]
            const z = vx * fx + vy * fy + vz * fz
            if (z <= 0) continue
            const x = cx + R * (vx * rx + vy * ry)
            const y = cy - R * (vx * ux + vy * uy + vz * uz)
            if (x < -4 || x > w + 4 || y < -4 || y > h + 4) continue
            const p = paths[Math.min(BANDS - 1, Math.floor(z * BANDS))]
            p.moveTo(x + rad, y)
            p.arc(x, y, rad, 0, Math.PI * 2)
          }
          for (let b = 0; b < BANDS; b++) {
            lctx.globalAlpha = alpha * (0.16 + 0.64 * ((b + 0.5) / BANDS))
            lctx.fill(paths[b])
          }
        }
      }
      ctx.save()
      ctx.setTransform(1, 0, 0, 1, 0, 0)
      ctx.drawImage(layer, 0, 0)
      ctx.restore()
      ctx.globalAlpha = cam.a

      // the accounts: they light up one after another, then stay as the money's ends
      const ringOn = sc === "loop" || sc === "decide"
      const pinsOn = sc === "all" || sc === "net" || ringOn
      if (pinsOn) {
        PINS.forEach((v, i) => {
          const [x, y, z] = proj(v)
          if (z <= 0) return
          if (sc === "all") {
            const t = age - 0.7 - i * 0.07
            if (t <= 0) return
            const s = popScale(Math.min(1, t / 0.45))
            const col = HARD.has(i) ? ORANGE : GREEN
            disc(x, y, 14 * s, `rgba(${col},0.16)`)
            disc(x, y, 6.5 * s, "#fff")
            disc(x, y, 4.5 * s, `rgb(${col})`)
            if (HARD.has(i)) {
              const ph = (now / 1400) % 1
              ctx.strokeStyle = `rgba(${col},${1 - ph})`
              ctx.lineWidth = 2
              ctx.beginPath()
              ctx.arc(x, y, 6 + ph * 16, 0, Math.PI * 2)
              ctx.stroke()
            }
          } else if (!(ringOn && RING.includes(i))) {
            disc(x, y, 4.5, "#fff")
            disc(x, y, 3, `rgba(${GREEN},${ringOn ? 0.45 : 0.9})`)
          }
        })
      }

      // payments: one takes off every so often, flies, lands with its label, and fades
      const flying = sc === "hello" || sc === "end" || sc === "net"
      if (!still && flying && now > nextArc && arcs.length < 8) {
        const local = sc === "net"
        const pool = (local ? PINS : WORLD_CITIES).filter((v) => {
          const [x, y, z] = proj(v)
          if (z < 0.2 || y > h * 0.9) return false
          if (local) return y > h * 0.1
          return narrow
            ? y > h * 0.74
            : x > w * 0.52 && y > h * 0.1 && x < w * 0.97
        })
        if (pool.length > 1) {
          const from = pool[Math.floor(Math.random() * pool.length)]
          let to = from
          while (to === from) to = pool[Math.floor(Math.random() * pool.length)]
          const pair = local
            ? AMOUNTS[said++ % AMOUNTS.length]
            : SAYS[said++ % SAYS.length]
          arcs.push({
            from,
            to,
            far: !local,
            born: now,
            hue: HUES[said % HUES.length],
            label: tx(pair[0], pair[1]),
          })
        }
        nextArc = now + (local ? 280 : 520)
      }
      arcs = arcs.filter((a) => now - a.born < 3200)
      const fade = ringOn ? 0.2 : 1
      for (const a of arcs) {
        const t = (now - a.born) / 1000
        const head = Math.min(1, t / 1.1)
        const tail = Math.max(0, (t - 1.7) / 1.0)
        const pts = a.far
          ? greatCircle(a.from, a.to).map(([v, alt]) => proj(v, alt))
          : bow(proj(a.from), proj(a.to), 0.22)
        line(pts, tail, head, a.hue, fade, 1.8)
        if (head < 1) {
          headDot(pts, head, a.hue[1], fade)
          continue
        }
        if (ringOn || t > 2.9) continue
        const end = pts[pts.length - 1]
        if (end[2] < 0.1) continue
        if (a.box === undefined) a.box = place(a.label, end[0], end[1], arcs)
        if (a.box)
          label(
            a.label,
            a.hue[1],
            a.box,
            end[0],
            end[1],
            Math.min(1, (t - 1.1) * 5) * Math.min(1, (2.9 - t) * 4),
          )
      }

      // the loop: five accounts passing the same money round
      if (ringOn) {
        const nodes = RING.map((i) => proj(PINS[i]))
        const mx = nodes.reduce((s, p) => s + p[0], 0) / nodes.length
        const my = nodes.reduce((s, p) => s + p[1], 0) / nodes.length
        nodes.forEach((p, i) => {
          const q = nodes[(i + 1) % nodes.length]
          // bow each hop away from the middle, so the five read as one loop
          const ox = (p[0] + q[0]) / 2 - mx
          const oy = (p[1] + q[1]) / 2 - my
          const side = Math.sign(-(q[1] - p[1]) * ox + (q[0] - p[0]) * oy) || 1
          const pts = bow(p, q, 0.2 * side)
          const grow = Math.min(1, Math.max(0, (age - i * 0.18) / 0.7))
          line(pts, 0, grow, LOOP, 1, 2.6)
          if (grow < 1) return
          arrow(pts, 0.55, LOOP[1])
          headDot(pts, (now / 1300 + i * 0.2) % 1, LOOP[1], 1)
        })
        const pulse = 1 + 0.25 * Math.sin(now / 220)
        for (const [x, y, z] of nodes) {
          if (z <= 0) continue
          disc(x, y, 7, "#fff")
          ctx.strokeStyle = `rgb(${LOOP[0]})`
          ctx.lineWidth = 2.4
          ctx.beginPath()
          ctx.arc(x, y, 7 * pulse, 0, Math.PI * 2)
          ctx.stroke()
        }
        // the page's note sits beside the loop (above it on a phone)
        const fx2 = narrow ? w / 2 : Math.max(...nodes.map((p) => p[0])) + 150
        const fy2 = narrow ? Math.min(...nodes.map((p) => p[1])) - 92 : my
        const at = `${Math.round(fx2)},${Math.round(fy2)}`
        if (at !== flagAt) {
          flagAt = at
          host.current?.style.setProperty("--loopx", `${Math.round(fx2)}px`)
          host.current?.style.setProperty("--loopy", `${Math.round(fy2)}px`)
        }
      }

      function disc(x: number, y: number, r: number, fill: string) {
        ctx!.fillStyle = fill
        ctx!.beginPath()
        ctx!.arc(x, y, r, 0, Math.PI * 2)
        ctx!.fill()
      }
      /** One stroke from `from` to `to` (fractions of the path), fading in toward its head. */
      function line(
        pts: Pt[],
        from: number,
        to: number,
        [from0, to0]: [string, string],
        dim: number,
        width: number,
      ) {
        const n = pts.length - 1
        const i0 = Math.floor(from * n)
        const i1 = Math.ceil(to * n)
        if (i1 <= i0) return
        const a = pts[i0]
        const b = pts[i1]
        const grad = ctx!.createLinearGradient(a[0], a[1], b[0], b[1])
        grad.addColorStop(0, `rgba(${from0},${0.25 * dim})`)
        grad.addColorStop(1, `rgba(${to0},${dim})`)
        ctx!.strokeStyle = grad
        ctx!.lineWidth = width
        ctx!.lineCap = "round"
        ctx!.lineJoin = "round"
        ctx!.beginPath()
        let open = false
        for (let i = i0; i <= i1; i++) {
          const p = pts[i]
          if (p[2] < -0.05) {
            open = false
            continue
          }
          if (open) ctx!.lineTo(p[0], p[1])
          else ctx!.moveTo(p[0], p[1])
          open = true
        }
        ctx!.stroke()
      }
      function at(pts: Pt[], t: number) {
        return pts[Math.min(pts.length - 1, Math.round(t * (pts.length - 1)))]
      }
      function headDot(pts: Pt[], t: number, rgb: string, dim: number) {
        const [x, y, z] = at(pts, t)
        if (z < -0.05) return
        disc(x, y, 8, `rgba(${rgb},${0.18 * dim})`)
        disc(x, y, 3.4, `rgba(${rgb},${dim})`)
      }
      function arrow(pts: Pt[], t: number, rgb: string) {
        const [x, y] = at(pts, t)
        const [x2, y2] = at(pts, t + 0.04)
        const ang = Math.atan2(y2 - y, x2 - x)
        ctx!.save()
        ctx!.translate(x, y)
        ctx!.rotate(ang)
        ctx!.strokeStyle = `rgb(${rgb})`
        ctx!.lineWidth = 2.2
        ctx!.lineCap = "round"
        ctx!.lineJoin = "round"
        ctx!.beginPath()
        ctx!.moveTo(-5, -5)
        ctx!.lineTo(1, 0)
        ctx!.lineTo(-5, 5)
        ctx!.stroke()
        ctx!.restore()
      }
      function width(text: string) {
        let tw = widths.get(text)
        if (tw === undefined) {
          ctx!.font = "600 12.5px 'Inter Variable', system-ui, sans-serif"
          tw = ctx!.measureText(text).width
          widths.set(text, tw)
        }
        return tw
      }
      /** A spot for a label above (x, y), or null if it would cover a label already showing. */
      function place(text: string, x: number, y: number, others: Arc[]) {
        const bw = width(text) + 34
        const b: [number, number, number, number] = [x - bw / 2, y - 40, bw, 28]
        if (b[0] < 8 || b[0] + bw > w - 8 || b[1] < 64) return null
        const taken = others.some(
          (o) =>
            o.box &&
            b[0] < o.box[0] + o.box[2] + 6 &&
            o.box[0] < b[0] + b[2] + 6 &&
            b[1] < o.box[1] + o.box[3] + 6 &&
            o.box[1] < b[1] + b[3] + 6,
        )
        return taken ? null : b
      }
      function label(
        text: string,
        rgb: string,
        [bx, by, bw, bh]: [number, number, number, number],
        x: number,
        y: number,
        o: number,
      ) {
        if (o <= 0) return
        const lift = (1 - o) * 6
        ctx!.globalAlpha = o * cam.a
        ctx!.shadowColor = "rgba(0,0,0,0.14)"
        ctx!.shadowBlur = 12
        ctx!.shadowOffsetY = 3
        ctx!.fillStyle = "#fff"
        ctx!.beginPath()
        ctx!.roundRect(bx, by + lift, bw, bh, 14)
        ctx!.fill()
        ctx!.shadowColor = "transparent"
        ctx!.font = "600 12.5px 'Inter Variable', system-ui, sans-serif"
        disc(bx + 14, by + lift + bh / 2, 3.5, `rgb(${rgb})`)
        ctx!.fillStyle = "#151515"
        ctx!.fillText(text, bx + 23, by + lift + 18.5)
        disc(x, y, 3.5, `rgb(${rgb})`)
        ctx!.globalAlpha = cam.a
      }
    }
    raf = requestAnimationFrame(draw)
    return () => {
      cancelAnimationFrame(raf)
      ro.disconnect()
    }
  }, [scene, host])

  return <canvas ref={canvas} className="globe" aria-hidden />
}

/** 0→1 with a small overshoot, for things that pop in. */
function popScale(t: number) {
  const c = 1.7
  return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2
}
