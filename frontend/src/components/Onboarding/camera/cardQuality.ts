// CAP-2 (D-033): image quality measured on the card itself, straightened. GUIDANCE ONLY:
// the server quality gate (#1) decides on the uploaded frame.
//
// The card is warped to a canonical 428 × 270 (5 px/mm) for exposure and glare, and its text
// tiles to 856 × 540 (10 px/mm) for sharpness, so the numbers do not depend on how far away
// the card is. Until M1's card layout manifest exists, "text" is the tiles of a 4 × 3 grid
// with the most print (`TODO(M1 layout)`: use the manifest's field regions).

import { type Homography, homography, warp } from "./homography"
import {
  type Blob,
  blurEffect,
  components,
  type Exposure,
  exposure,
  overlap,
  type Point,
  percentile,
  type Rect,
  sobel,
  toGray,
  toMinChannel,
} from "./pixels"

export const SMALL = { w: 428, h: 270 } // 5 px/mm
export const FULL = { w: 856, h: 540 } // 10 px/mm
const GRID = { cols: 4, rows: 3 }
const GLARE_SCALE = 4 // glare is searched on SMALL / 4
const GLARE_ABOVE_MEDIAN = 35

export interface CardQuality {
  // 1 − the blur effect (pixels.blurEffect) of the text tiles, their median, at the camera's
  // own resolution capped at 10 px/mm. 1 = sharp.
  sharpness: number
  exposure: Exposure
  glare: boolean // a specular blob over a text tile
  glareBlobs: number
  textTiles: number
}

const corners = (w: number, h: number): Point[] => [
  { x: 0, y: 0 },
  { x: w, y: 0 },
  { x: w, y: h },
  { x: 0, y: h },
]

/** h maps output → source; the result maps output shifted by (dx, dy) → source. */
function shifted(h: Homography, dx: number, dy: number): Homography {
  const out = Float64Array.from(h)
  out[2] = h[0] * dx + h[1] * dy + h[2]
  out[5] = h[3] * dx + h[4] * dy + h[5]
  out[8] = h[6] * dx + h[7] * dy + h[8]
  return out
}

/** The grid tiles (on SMALL) with the most print: the stand-in for the layout's text fields. */
function textTiles(small: Float32Array): Rect[] {
  const { mag } = sobel(small, SMALL.w, SMALL.h)
  const tw = SMALL.w / GRID.cols
  const th = SMALL.h / GRID.rows
  const tiles: { r: Rect; energy: number }[] = []
  for (let r = 0; r < GRID.rows; r++) {
    for (let c = 0; c < GRID.cols; c++) {
      const rect = { x: c * tw, y: r * th, w: tw, h: th }
      let e = 0
      for (let y = Math.ceil(rect.y); y < rect.y + rect.h; y++)
        for (let x = Math.ceil(rect.x); x < rect.x + rect.w; x++)
          e += mag[y * SMALL.w + x]
      tiles.push({ r: rect, energy: e / (tw * th) })
    }
  }
  // Relative to the strongest tile, so the choice does not move with exposure.
  const max = Math.max(...tiles.map((t) => t.energy))
  return tiles.filter((t) => max > 0 && t.energy >= 0.5 * max).map((t) => t.r)
}

function glareBlobs(
  small: Float32Array,
  smallMin: Float32Array,
  median: number,
  text: Rect[],
): { blobs: Blob[]; overText: boolean } {
  const w = Math.floor(SMALL.w / GLARE_SCALE)
  const h = Math.floor(SMALL.h / GLARE_SCALE)
  const mask = new Uint8Array(w * h)
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let luma = 0
      let min = 255
      for (let sy = 0; sy < GLARE_SCALE; sy++) {
        for (let sx = 0; sx < GLARE_SCALE; sx++) {
          const i = (y * GLARE_SCALE + sy) * SMALL.w + x * GLARE_SCALE + sx
          luma += small[i]
          min = Math.min(min, smallMin[i])
        }
      }
      luma /= GLARE_SCALE * GLARE_SCALE
      // Saturated in every channel and clearly above the card's own level (a light card
      // is ~215: "median + 60" could never fire on it).
      if (luma >= 250 && min >= 245 && luma >= median + GLARE_ABOVE_MEDIAN)
        mask[y * w + x] = 1
    }
  }
  // Stricter than a white print area on a light card: on 211 real ID photos the earlier
  // limits (245 / 235 / +25, 0.4%) flagged 37, many of them white card ground.
  const minArea = 0.01 * w * h
  const blobs = components(mask, w, h).filter((b) => b.area >= minArea)
  const overText = blobs.some((b) =>
    text.some((t) => {
      const box = {
        x: b.box.x * GLARE_SCALE,
        y: b.box.y * GLARE_SCALE,
        w: b.box.w * GLARE_SCALE,
        h: b.box.h * GLARE_SCALE,
      }
      return overlap(box, t) >= 0.03 * t.w * t.h
    }),
  )
  return { blobs, overText }
}

/**
 * Quality of the card whose corners (TL, TR, BR, BL) are `quad`, in the pixel coordinates of
 * `rgba` (`w × h`, a native-resolution crop of the frame around the card).
 */
export function measureCard(
  rgba: Uint8ClampedArray,
  w: number,
  h: number,
  quad: Point[],
): CardQuality {
  const gray = toGray(rgba)
  const min = toMinChannel(rgba)
  const toSmall = homography(corners(SMALL.w, SMALL.h), quad)
  const small = warp(gray, w, h, toSmall, SMALL.w, SMALL.h)
  const smallMin = warp(min, w, h, toSmall, SMALL.w, SMALL.h)
  const exp = exposure(small)

  const text = textTiles(small)
  // Sharpness is measured at the camera's own resolution, capped at 10 px/mm: upsampling a
  // 5 px/mm card to 10 px/mm halves every gradient and made sharp webcam frames read as blurred.
  const f = Math.min(1, pxPerMm(quad) / 10)
  const toFull = homography(corners(FULL.w * f, FULL.h * f), quad)
  const scale = (FULL.w / SMALL.w) * f
  const scores = text.map((t) => {
    const tw = Math.round(t.w * scale)
    const th = Math.round(t.h * scale)
    const patch = warp(
      gray,
      w,
      h,
      shifted(toFull, t.x * scale, t.y * scale),
      tw,
      th,
    )
    return 1 - blurEffect(patch, tw, th)
  })
  const glare = glareBlobs(small, smallMin, exp.median, text)
  return {
    sharpness: scores.length ? percentile(scores, 0.5) : 0,
    exposure: exp,
    glare: glare.overText,
    glareBlobs: glare.blobs.length,
    textTiles: text.length,
  }
}

/** The straightened card as RGBA at 10 px/mm, for the side check (a face on the front). */
export function rectifyRgba(
  rgba: Uint8ClampedArray,
  w: number,
  h: number,
  quad: Point[],
): ImageData {
  const toFull = homography(corners(FULL.w, FULL.h), quad)
  const out = new Uint8ClampedArray(FULL.w * FULL.h * 4)
  for (let c = 0; c < 3; c++) {
    const channel = new Float32Array(w * h)
    for (let i = 0; i < channel.length; i++) channel[i] = rgba[i * 4 + c]
    const warped = warp(channel, w, h, toFull, FULL.w, FULL.h)
    for (let i = 0; i < warped.length; i++) out[i * 4 + c] = warped[i]
  }
  for (let i = 0; i < FULL.w * FULL.h; i++) out[i * 4 + 3] = 255
  return new ImageData(out, FULL.w, FULL.h)
}

/** Pixels per millimetre the frame gives the card: below 8, OCR (#2) struggles. */
export function pxPerMm(quad: Point[]): number {
  const top = Math.hypot(quad[1].x - quad[0].x, quad[1].y - quad[0].y)
  const bottom = Math.hypot(quad[2].x - quad[3].x, quad[2].y - quad[3].y)
  return (top + bottom) / 2 / 85.6
}
