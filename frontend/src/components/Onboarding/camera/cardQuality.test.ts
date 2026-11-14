/// <reference types="bun" />
import { describe, expect, test } from "bun:test"

import { measureCard, pxPerMm } from "./cardQuality"

// A 1100 × 700 frame: dark table, a card at 10 px/mm with text lines, optionally blurred,
// dimmed or with a glare spot.
const W = 1100
const H = 700
const QUAD = [
  { x: 122, y: 80 },
  { x: 978, y: 80 },
  { x: 978, y: 620 },
  { x: 122, y: 620 },
]

function frame(opts: { blur?: number; gain?: number; glare?: boolean } = {}) {
  const gray = new Float32Array(W * H).fill(40)
  for (let y = 80; y < 620; y++) {
    for (let x = 122; x < 978; x++) {
      const cy = y - 80
      const cx = x - 122
      let v = 215
      if (cx > 330 && cx < 820 && cy > 120 && Math.floor(cy / 7) % 3 === 0)
        v = 60
      if (cx > 330 && cx < 820 && cy > 120 && Math.floor(cx / 5) % 4 === 0)
        v = Math.min(v, 150)
      gray[y * W + x] = v
    }
  }
  let g = gray
  for (let pass = 0; pass < (opts.blur ?? 0); pass++) {
    const out = new Float32Array(W * H)
    for (let y = 1; y < H - 1; y++)
      for (let x = 1; x < W - 1; x++) {
        let s = 0
        for (let dy = -1; dy <= 1; dy++)
          for (let dx = -1; dx <= 1; dx++) s += g[(y + dy) * W + x + dx]
        out[y * W + x] = s / 9
      }
    g = out
  }
  const rgba = new Uint8ClampedArray(W * H * 4)
  for (let i = 0; i < W * H; i++) {
    let v = g[i] * (opts.gain ?? 1)
    const x = i % W
    const y = (i - x) / W
    if (opts.glare && Math.hypot(x - 700, y - 330) < 45) v = 255
    rgba[i * 4] = v
    rgba[i * 4 + 1] = v
    rgba[i * 4 + 2] = v
    rgba[i * 4 + 3] = 255
  }
  return rgba
}

describe("measureCard", () => {
  test("blur lowers the sharpness score, monotonically", () => {
    const s = [0, 2, 4].map(
      (blur) => measureCard(frame({ blur }), W, H, QUAD).sharpness,
    )
    console.log(
      "sharpness at blur 0, 2, 4:",
      s.map((v) => v.toFixed(2)).join(", "),
    )
    expect(s[0]).toBeGreaterThan(s[1])
    expect(s[1]).toBeGreaterThan(s[2])
  })

  test("sharpness does not depend on exposure", () => {
    const bright = measureCard(frame(), W, H, QUAD).sharpness
    const dim = measureCard(frame({ gain: 0.5 }), W, H, QUAD).sharpness
    expect(Math.abs(bright - dim) / bright).toBeLessThan(0.1)
  })

  test("a dim card reads as dark; a glare spot over the text is glare", () => {
    expect(
      measureCard(frame({ gain: 0.3 }), W, H, QUAD).exposure.median,
    ).toBeLessThan(70)
    expect(measureCard(frame(), W, H, QUAD).glare).toBe(false)
    expect(measureCard(frame({ glare: true }), W, H, QUAD).glare).toBe(true)
  })

  test("px per mm", () => {
    expect(pxPerMm(QUAD)).toBeCloseTo(10, 1)
  })
})
