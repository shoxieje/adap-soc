/// <reference types="bun" />
import { describe, expect, test } from "bun:test"

import { detectQuad, ID1_ASPECT, TEXTURED_RANGE } from "./cardDetect"
import { apply, homography } from "./homography"
import type { Point } from "./pixels"

const W = 320
const H = 180
const GUIDE = { x: 60, y: 30, w: 200, h: 200 / ID1_ASPECT }

/** A dark table with a light card (print stripes inside) whose corners are `c`. */
function scene(c: Point[] | null, noise = 6): Float32Array {
  const img = new Float32Array(W * H)
  const toCard = c
    ? homography(c, [
        { x: 0, y: 0 },
        { x: 1, y: 0 },
        { x: 1, y: 1 },
        { x: 0, y: 1 },
      ])
    : null
  let seed = 7
  const rand = () => {
    seed = (seed * 1103515245 + 12345) % 2147483648
    return seed / 2147483648
  }
  const shade = (x: number, y: number) => {
    if (!toCard) return 40
    const p = apply(toCard, x, y)
    if (p.x < 0 || p.x > 1 || p.y < 0 || p.y > 1) return 40
    // Text lines on the right 60%, a portrait block on the left.
    if (p.x > 0.38 && p.x < 0.95 && Math.floor(p.y * 24) % 3 === 0 && p.y > 0.2)
      return 70
    if (p.x > 0.06 && p.x < 0.32 && p.y > 0.25 && p.y < 0.85) return 120
    return 200
  }
  // 4 × 4 supersampling: a real frame downsampled to 320 px has smooth, not stair-step, edges.
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      let v = 0
      for (let sy = 0; sy < 4; sy++)
        for (let sx = 0; sx < 4; sx++)
          v += shade(x + (sx + 0.5) / 4, y + (sy + 0.5) / 4)
      img[y * W + x] = v / 16 + (rand() - 0.5) * noise
    }
  }
  return img
}

function rect(
  cx: number,
  cy: number,
  width: number,
  angleDeg: number,
  aspect = ID1_ASPECT,
) {
  const a = (angleDeg * Math.PI) / 180
  const hw = width / 2
  const hh = width / aspect / 2
  return [
    [-hw, -hh],
    [hw, -hh],
    [hw, hh],
    [-hw, hh],
  ].map(([x, y]) => ({
    x: cx + x * Math.cos(a) - y * Math.sin(a),
    y: cy + x * Math.sin(a) + y * Math.cos(a),
  }))
}

const near = (a: Point, b: Point, tol: number) =>
  Math.hypot(a.x - b.x, a.y - b.y) <= tol

describe("detectQuad", () => {
  test("finds a level card and orders its corners TL, TR, BR, BL", () => {
    const truth = rect(160, 90, 200, 0)
    const q = detectQuad(scene(truth), W, H, GUIDE)
    expect(q).not.toBeNull()
    q!.corners.forEach((p, i) => {
      expect(near(p, truth[i], 3)).toBe(true)
    })
    expect(q!.portrait).toBe(false)
    expect(q!.textured).toBeGreaterThanOrEqual(TEXTURED_RANGE[0])
    expect(q!.textured).toBeLessThanOrEqual(TEXTURED_RANGE[1])
  })

  test("finds a card tilted by 6°", () => {
    const truth = rect(165, 92, 190, 6)
    const q = detectQuad(scene(truth), W, H, GUIDE)
    expect(q).not.toBeNull()
    q!.corners.forEach((p, i) => {
      expect(near(p, truth[i], 4)).toBe(true)
    })
  })

  test("marks a card held upright as portrait", () => {
    const truth = rect(160, 90, 100, 0, 1 / ID1_ASPECT)
    const q = detectQuad(scene(truth), W, H, GUIDE)
    expect(q?.portrait).toBe(true)
  })

  test("an empty table is not a card", () => {
    expect(detectQuad(scene(null), W, H, GUIDE)).toBeNull()
  })

  test("a square is not a card", () => {
    expect(detectQuad(scene(rect(160, 90, 120, 0, 1)), W, H, GUIDE)).toBeNull()
  })
})

describe("homography", () => {
  test("maps the four corners exactly", () => {
    const from = [
      { x: 0, y: 0 },
      { x: 856, y: 0 },
      { x: 856, y: 540 },
      { x: 0, y: 540 },
    ]
    const to = rect(500, 300, 600, 7)
    const h = homography(from, to)
    from.forEach((p, i) => {
      expect(near(apply(h, p.x, p.y), to[i], 1e-6)).toBe(true)
    })
  })
})
