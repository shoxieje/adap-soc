// Perspective maps between the canonical card and the card in the frame, and a bilinear warp.

import type { Point } from "./pixels"

/** A 3×3 homography, row-major, h[8] = 1. */
export type Homography = Float64Array

/** The homography that maps each `from[i]` to `to[i]` (four point pairs, no three collinear). */
export function homography(from: Point[], to: Point[]): Homography {
  // Unknowns h0..h7; two equations per pair.
  const a: number[][] = []
  for (let i = 0; i < 4; i++) {
    const { x, y } = from[i]
    const { x: u, y: v } = to[i]
    a.push([x, y, 1, 0, 0, 0, -u * x, -u * y, u])
    a.push([0, 0, 0, x, y, 1, -v * x, -v * y, v])
  }
  // Gaussian elimination with partial pivoting on the 8×9 augmented matrix.
  for (let c = 0; c < 8; c++) {
    let p = c
    for (let r = c + 1; r < 8; r++) {
      if (Math.abs(a[r][c]) > Math.abs(a[p][c])) p = r
    }
    if (Math.abs(a[p][c]) < 1e-12) throw new Error("degenerate quad")
    ;[a[c], a[p]] = [a[p], a[c]]
    for (let r = 0; r < 8; r++) {
      if (r === c) continue
      const f = a[r][c] / a[c][c]
      for (let k = c; k < 9; k++) a[r][k] -= f * a[c][k]
    }
  }
  const h = new Float64Array(9)
  for (let i = 0; i < 8; i++) h[i] = a[i][8] / a[i][i]
  h[8] = 1
  return h
}

export function apply(h: Homography, x: number, y: number): Point {
  const d = h[6] * x + h[7] * y + h[8]
  return {
    x: (h[0] * x + h[1] * y + h[2]) / d,
    y: (h[3] * x + h[4] * y + h[5]) / d,
  }
}

/**
 * `dw × dh` output where pixel (x, y) samples `src` at `h(x, y)` (h maps output → source),
 * bilinear; outside the source is 0.
 */
export function warp(
  src: Float32Array,
  sw: number,
  sh: number,
  h: Homography,
  dw: number,
  dh: number,
): Float32Array {
  const out = new Float32Array(dw * dh)
  for (let y = 0; y < dh; y++) {
    for (let x = 0; x < dw; x++) {
      const d = h[6] * x + h[7] * y + h[8]
      const sx = (h[0] * x + h[1] * y + h[2]) / d
      const sy = (h[3] * x + h[4] * y + h[5]) / d
      const x0 = Math.floor(sx)
      const y0 = Math.floor(sy)
      if (x0 < 0 || y0 < 0 || x0 >= sw - 1 || y0 >= sh - 1) continue
      const fx = sx - x0
      const fy = sy - y0
      const i = y0 * sw + x0
      const top = src[i] * (1 - fx) + src[i + 1] * fx
      const bottom = src[i + sw] * (1 - fx) + src[i + sw + 1] * fx
      out[y * dw + x] = top * (1 - fy) + bottom * fy
    }
  }
  return out
}
