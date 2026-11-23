// Stand-in pictures for the seeded applicants, who never stood in front of a camera. Drawn on
// a canvas on our own layout, never the official card design, and always watermarked
// MẪU / SPECIMEN – SYNTHETIC. The face is a silhouette: no faces, real or generated.

import type { CardField } from "@/api/types"

const cache = new Map<string, string>()
const W = 720
const H = 454

function canvas(w = W, h = H) {
  const c = document.createElement("canvas")
  c.width = w
  c.height = h
  return [c, c.getContext("2d") as CanvasRenderingContext2D] as const
}

function watermark(g: CanvasRenderingContext2D, w: number, h: number) {
  g.save()
  g.translate(w / 2, h / 2)
  g.rotate(-0.22)
  g.font = "bold 34px system-ui, sans-serif"
  g.textAlign = "center"
  g.fillStyle = "rgba(200, 30, 30, 0.45)"
  g.fillText("MẪU / SPECIMEN – SYNTHETIC", 0, 10)
  g.restore()
}

function card(side: "front" | "back", fields: CardField[]) {
  const [c, g] = canvas()
  g.fillStyle = "#2a2c30"
  g.fillRect(0, 0, W, H)
  const x = 40
  const y = 40
  const w = W - 80
  const h = H - 80
  g.fillStyle = "#eceee8"
  g.beginPath()
  g.roundRect(x, y, w, h, 18)
  g.fill()
  const v = (k: CardField["key"]) =>
    fields.find((f) => f.key === k)?.value ?? ""
  g.fillStyle = "#1e2626"
  if (side === "front") {
    g.fillStyle = "#c9d3cf"
    g.fillRect(x, y, w, 50)
    g.fillStyle = "#1e2626"
    g.font = "bold 22px system-ui, sans-serif"
    g.fillText("THẺ CĂN CƯỚC MẪU", x + 18, y + 33)
    g.fillStyle = "#b7bab8"
    g.fillRect(x + 22, y + 72, 130, 170)
    const rows: [string, string][] = [
      ["Số", v("id_number")],
      ["Họ và tên", v("full_name")],
      ["Ngày sinh", v("date_of_birth")],
      ["Giới tính", v("sex")],
      ["Nơi thường trú", v("address")],
    ]
    rows.forEach(([k, val], i) => {
      g.fillStyle = "#666"
      g.font = "13px system-ui, sans-serif"
      g.fillText(k, x + 175, y + 80 + i * 52)
      g.fillStyle = "#111"
      g.font = "bold 18px system-ui, sans-serif"
      g.fillText(val, x + 175, y + 100 + i * 52, w - 195)
    })
  } else {
    g.fillStyle = "#cdaf5a"
    g.fillRect(x + 30, y + 30, 70, 56)
    g.fillStyle = "#111"
    for (let i = 0; i < 12; i++)
      for (let j = 0; j < 12; j++)
        if ((i * 7 + j * 13 + i * j) % 3 === 0)
          g.fillRect(x + w - 150 + i * 10, y + 24 + j * 10, 10, 10)
    g.font = "16px system-ui, sans-serif"
    g.fillText(`Có giá trị đến: ${v("expiry")}`, x + 30, y + 140)
    g.font = "20px ui-monospace, monospace"
    const id = v("id_number")
    for (let i = 0; i < 3; i++)
      g.fillText(`IDVNM${id}<<<<<<<<<<<`.slice(0, 30), x + 30, y + 240 + i * 30)
  }
  watermark(g, W, H)
  return c.toDataURL("image/jpeg", 0.8)
}

function silhouette() {
  const [c, g] = canvas(480, 640)
  g.fillStyle = "#d9dbdd"
  g.fillRect(0, 0, 480, 640)
  g.fillStyle = "#9da1a6"
  g.beginPath()
  g.ellipse(240, 250, 95, 120, 0, 0, Math.PI * 2)
  g.fill()
  g.beginPath()
  g.ellipse(240, 640, 210, 190, 0, Math.PI, 0)
  g.fill()
  watermark(g, 480, 640)
  return c.toDataURL("image/jpeg", 0.8)
}

export function specimen(
  key: string,
  kind: "front" | "back" | "selfie",
  fields: CardField[],
) {
  const hit = cache.get(key)
  if (hit) return hit
  try {
    const url = kind === "selfie" ? silhouette() : card(kind, fields)
    cache.set(key, url)
    return url
  } catch {
    return null
  }
}
