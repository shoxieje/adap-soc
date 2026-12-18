// Stand-in pictures for the seeded applicants, who never stood in front of a camera. Drawn on
// a canvas to look like a photo of a card on a desk, on our own layout, never the official card
// design, and always watermarked MẪU / SPECIMEN – SYNTHETIC. The face is a blurred silhouette
// under a censor bar: no faces, real or generated.

import type { CardField } from "@/api/types"
import { getLocale, tx } from "@/lib/i18n"

const cache = new Map<string, string>()
const W = 720
const H = 540
const SANS = "system-ui, -apple-system, sans-serif"

function canvas(w = W, h = H) {
  const c = document.createElement("canvas")
  c.width = w
  c.height = h
  return [c, c.getContext("2d") as CanvasRenderingContext2D] as const
}

/** A small deterministic random stream, so a card looks the same on every render. */
function rng(seed: string) {
  let s = 0
  for (const ch of seed) s = (s * 31 + ch.charCodeAt(0)) >>> 0
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0
    return s / 2 ** 32
  }
}

function watermark(g: CanvasRenderingContext2D, w: number, h: number) {
  g.save()
  g.translate(w / 2, h / 2)
  g.rotate(-0.18)
  g.font = `600 22px ${SANS}`
  g.textAlign = "center"
  g.fillStyle = "rgba(200, 30, 30, 0.55)"
  g.fillText("MẪU / SPECIMEN – SYNTHETIC", 0, 8)
  g.restore()
}

/** A dark desk with soft light from the top left, as a phone photo of a card would have. */
function desk(g: CanvasRenderingContext2D, w: number, h: number) {
  const bg = g.createRadialGradient(w * 0.3, h * 0.2, 40, w * 0.5, h * 0.5, w)
  bg.addColorStop(0, "#4a4744")
  bg.addColorStop(1, "#1c1b1a")
  g.fillStyle = bg
  g.fillRect(0, 0, w, h)
}

/** The card's body: rounded, tilted a little, with a shadow and a fine wave pattern. */
function body(g: CanvasRenderingContext2D, rand: () => number) {
  const cw = 600
  const ch = 378
  g.translate(W / 2, H / 2)
  g.rotate((rand() - 0.5) * 0.05)
  g.translate(-cw / 2, -ch / 2)
  g.save()
  g.shadowColor = "rgba(0,0,0,0.55)"
  g.shadowBlur = 24
  g.shadowOffsetY = 10
  g.beginPath()
  g.roundRect(0, 0, cw, ch, 22)
  const face = g.createLinearGradient(0, 0, cw, ch)
  face.addColorStop(0, "#eef1ec")
  face.addColorStop(0.55, "#e3e9e6")
  face.addColorStop(1, "#d9e1e0")
  g.fillStyle = face
  g.fill()
  g.restore()
  g.save()
  g.beginPath()
  g.roundRect(0, 0, cw, ch, 22)
  g.clip()
  g.strokeStyle = "rgba(60, 110, 120, 0.10)"
  g.lineWidth = 1
  for (let k = 0; k < 26; k++) {
    g.beginPath()
    for (let x = 0; x <= cw; x += 6) {
      const y = k * 16 + Math.sin(x / 38 + k * 0.6) * 7
      x === 0 ? g.moveTo(x, y) : g.lineTo(x, y)
    }
    g.stroke()
  }
  // a glare across the laminate
  const glare = g.createLinearGradient(0, 0, cw, ch * 0.6)
  glare.addColorStop(0.35, "rgba(255,255,255,0)")
  glare.addColorStop(0.5, "rgba(255,255,255,0.28)")
  glare.addColorStop(0.62, "rgba(255,255,255,0)")
  g.fillStyle = glare
  g.fillRect(0, 0, cw, ch)
  g.restore()
  return { cw, ch }
}

function censoredPhoto(
  g: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
) {
  g.save()
  g.beginPath()
  g.roundRect(x, y, w, h, 6)
  g.clip()
  g.fillStyle = "#b9c3c6"
  g.fillRect(x, y, w, h)
  g.filter = "blur(7px)"
  g.fillStyle = "#6f7477"
  g.beginPath()
  g.ellipse(x + w / 2, y + h * 0.4, w * 0.27, h * 0.22, 0, 0, Math.PI * 2)
  g.fill()
  g.beginPath()
  g.ellipse(x + w / 2, y + h, w * 0.55, h * 0.32, 0, Math.PI, 0)
  g.fill()
  g.filter = "none"
  g.fillStyle = "#151515"
  g.fillRect(x, y + h * 0.3, w, h * 0.16)
  g.restore()
}

function field(
  g: CanvasRenderingContext2D,
  label: string,
  value: string,
  x: number,
  y: number,
  max: number,
  size = 17,
) {
  g.fillStyle = "#5d6668"
  g.font = `11px ${SANS}`
  g.fillText(label, x, y)
  g.fillStyle = "#151a1b"
  g.font = `600 ${size}px ${SANS}`
  g.fillText(value, x, y + size + 3, max)
}

/** Three QR finder squares and a deterministic module field. */
function qr(
  g: CanvasRenderingContext2D,
  x: number,
  y: number,
  size: number,
  rand: () => number,
) {
  const n = 25
  const m = size / n
  g.fillStyle = "#fff"
  g.fillRect(x - 6, y - 6, size + 12, size + 12)
  g.fillStyle = "#111"
  const finder = (fx: number, fy: number) => {
    g.fillRect(x + fx * m, y + fy * m, 7 * m, 7 * m)
    g.fillStyle = "#fff"
    g.fillRect(x + (fx + 1) * m, y + (fy + 1) * m, 5 * m, 5 * m)
    g.fillStyle = "#111"
    g.fillRect(x + (fx + 2) * m, y + (fy + 2) * m, 3 * m, 3 * m)
  }
  for (let i = 0; i < n; i++)
    for (let j = 0; j < n; j++) {
      const inFinder =
        (i < 8 && j < 8) || (i > n - 9 && j < 8) || (i < 8 && j > n - 9)
      if (!inFinder && rand() < 0.5)
        g.fillRect(x + i * m, y + j * m, m + 0.3, m + 0.3)
    }
  finder(0, 0)
  finder(n - 7, 0)
  finder(0, n - 7)
}

function card(key: string, side: "front" | "back", fields: CardField[]) {
  const [c, g] = canvas()
  const rand = rng(key)
  desk(g, W, H)
  g.save()
  const { cw, ch } = body(g, rand)
  const v = (k: CardField["key"]) =>
    fields.find((f) => f.key === k)?.value ?? ""
  if (side === "front") {
    g.fillStyle = "#1f4f57"
    g.font = `700 15px ${SANS}`
    g.fillText(tx("SPECIMEN IDENTITY CARD", "THẺ CĂN CƯỚC MẪU"), 28, 40)
    g.fillStyle = "#5d6668"
    g.font = `11px ${SANS}`
    g.fillText(
      tx(
        "Specimen identity card · sample data",
        "Specimen identity card · synthetic data",
      ),
      28,
      58,
    )
    censoredPhoto(g, 28, 84, 128, 166)
    const x = 182
    const max = cw - x - 28
    field(g, tx("ID Number", "Số định danh"), v("id_number"), x, 96, max, 22)
    field(g, tx("Full Name", "Họ và tên"), v("full_name"), x, 148, max)
    field(g, tx("Date of Birth", "Ngày sinh"), v("date_of_birth"), x, 196, 140)
    field(g, tx("Sex", "Giới tính"), v("sex"), x + 170, 196, 100)
    field(g, tx("Place of Origin", "Quê quán"), v("home"), x, 244, max)
    field(
      g,
      tx("Place of Residence", "Nơi thường trú"),
      v("address"),
      x,
      292,
      max,
    )
    field(
      g,
      tx("Date of Expiry", "Có giá trị đến"),
      v("expiry"),
      28,
      292,
      130,
      14,
    )
  } else {
    // chip
    const chip = g.createLinearGradient(30, 34, 100, 90)
    chip.addColorStop(0, "#d9bd6a")
    chip.addColorStop(1, "#a98a3c")
    g.fillStyle = chip
    g.beginPath()
    g.roundRect(32, 36, 72, 56, 8)
    g.fill()
    g.strokeStyle = "rgba(80,60,20,0.5)"
    g.lineWidth = 1
    g.strokeRect(50, 36, 36, 56)
    g.beginPath()
    g.moveTo(32, 64)
    g.lineTo(104, 64)
    g.stroke()
    qr(g, cw - 150, 30, 118, rand)
    field(g, tx("Date of Issue", "Ngày cấp"), "01/01/2024", 32, 130, 200, 15)
    field(
      g,
      tx("Personal Identification", "Đặc điểm nhận dạng"),
      tx("None", "Không"),
      32,
      178,
      260,
      15,
    )
    g.fillStyle = "rgba(255,255,255,0.55)"
    g.fillRect(0, ch - 112, cw, 112)
    g.fillStyle = "#1d2324"
    g.font = `20px "OCR B", "Courier New", ui-monospace, monospace`
    const id = v("id_number")
    const dob = v("date_of_birth").split("/").reverse().join("").slice(2)
    const name = v("full_name")
      .normalize("NFD")
      .replace(/[̀-ͯ]/g, "")
      .replace(/Đ/g, "D")
      .toUpperCase()
      .split(" ")
    const pad = (s: string) => s.padEnd(30, "<").slice(0, 30)
    const lines = [
      pad(`IDVNM${id}<<0`),
      pad(`${dob}0M${"2038010"}VNM`),
      pad(`${name[0]}<<${name.slice(1).join("<")}`),
    ]
    lines.forEach((l, i) => {
      g.fillText(l, 32, ch - 78 + i * 30)
    })
  }
  g.restore()
  watermark(g, W, H)
  return c.toDataURL("image/jpeg", 0.85)
}

function selfie() {
  const w = 480
  const h = 640
  const [c, g] = canvas(w, h)
  const wall = g.createLinearGradient(0, 0, w, h)
  wall.addColorStop(0, "#d8d2c8")
  wall.addColorStop(1, "#a9a39a")
  g.fillStyle = wall
  g.fillRect(0, 0, w, h)
  g.filter = "blur(16px)"
  g.fillStyle = "#5e5650"
  g.beginPath()
  g.ellipse(w / 2, 270, 105, 135, 0, 0, Math.PI * 2)
  g.fill()
  g.fillStyle = "#3d4248"
  g.beginPath()
  g.ellipse(w / 2, h + 30, 230, 210, 0, Math.PI, 0)
  g.fill()
  g.filter = "none"
  g.fillStyle = "#151515"
  g.fillRect(0, 222, w, 70)
  watermark(g, w, h)
  return c.toDataURL("image/jpeg", 0.85)
}

export function specimen(
  key: string,
  kind: "front" | "back" | "selfie",
  fields: CardField[],
) {
  const cacheKey = `${key}:${getLocale()}`
  const hit = cache.get(cacheKey)
  if (hit) return hit
  try {
    const url = kind === "selfie" ? selfie() : card(key, kind, fields)
    cache.set(cacheKey, url)
    return url
  } catch {
    return null
  }
}
