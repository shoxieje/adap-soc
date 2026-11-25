// CAP-2 (D-033): find the ID card's four corners in a downsampled frame. GUIDANCE ONLY: the
// quad drives the hints and auto-capture; it is never uploaded (#1 finds the card itself).
//
// Line-based, no dependency: Sobel → oriented Hough (two families, near-horizontal and
// near-vertical) → every 2 × 2 line combination scored as a quad with the ID-1 aspect ratio
// (85.6 × 54 mm) and the edge support along its sides. A finger across one side or a rounded
// corner does not break it, unlike a closed-contour search.
//
// Each side must differ from what is behind it, by size only (see sideContrast). The earlier
// same-sign rule found 4 of 12 frames of a real webcam clip with a card held in front of a
// face; size only finds 8, with 0 false finds on 34 frames without a card (2026-11-23).
// A trained document-corner model (DocCornerNet) found 0 of 12: it does not expect a card
// held in front of a face.

import {
  boundingBox,
  type Gradient,
  iou,
  type Point,
  percentile,
  type Rect,
  sobel,
} from "./pixels"

export const ID1_ASPECT = 85.6 / 54
const ASPECT_TOLERANCE = 0.12 // relative
const FAMILY_HALF_RANGE = 25 // degrees around each image axis
const VOTE_SPREAD = 3 // an edge pixel votes within ±3° of its own gradient direction
const PEAKS_PER_FAMILY = 6
const SIDE_SAMPLES = 20
const SIDE_END_SKIP = 0.08 // rounded corners
const MIN_SCORE = 0.45
const MIN_AREA_SHARE = 0.08
const TILE = 8
const CONTRAST_OFFSET = 3 // px either side of an edge
const MIN_SIDE_CONTRAST = 8 // gray levels, on every side

/** Corners in the coordinates of the analysed image, in order TL, TR, BR, BL. */
export interface Quad {
  corners: [Point, Point, Point, Point]
  support: [number, number, number, number] // top, right, bottom, left
  score: number
  portrait: boolean // held upright: drives "rotate the card", never captures
  textured: number // share of 8×8 tiles inside with texture: the card-likeness test
}

interface Line {
  theta: number // degrees: the normal's angle
  rho: number
  votes: number
}

function family(
  g: Gradient,
  w: number,
  h: number,
  threshold: number,
  centre: number, // 90 = near-horizontal lines, 0 = near-vertical lines
): Line[] {
  const diag = Math.ceil(Math.hypot(w, h))
  const nTheta = 2 * FAMILY_HALF_RANGE + 1
  const nRho = 2 * diag + 1
  const acc = new Uint16Array(nTheta * nRho)
  const cos = new Float64Array(nTheta)
  const sin = new Float64Array(nTheta)
  for (let t = 0; t < nTheta; t++) {
    const rad = ((centre - FAMILY_HALF_RANGE + t) * Math.PI) / 180
    cos[t] = Math.cos(rad)
    sin[t] = Math.sin(rad)
  }
  for (let y = 1; y < h - 1; y++) {
    for (let x = 1; x < w - 1; x++) {
      const i = y * w + x
      if (g.mag[i] <= threshold) continue
      // Gradient direction in (−90, 90] relative to `centre`.
      let phi = (Math.atan2(g.gy[i], g.gx[i]) * 180) / Math.PI - centre
      phi = ((((phi + 90) % 180) + 180) % 180) - 90
      if (Math.abs(phi) > FAMILY_HALF_RANGE + VOTE_SPREAD) continue
      const from = Math.max(
        0,
        Math.round(phi) - VOTE_SPREAD + FAMILY_HALF_RANGE,
      )
      const to = Math.min(
        nTheta - 1,
        Math.round(phi) + VOTE_SPREAD + FAMILY_HALF_RANGE,
      )
      for (let t = from; t <= to; t++) {
        const rho = Math.round(x * cos[t] + y * sin[t]) + diag
        acc[t * nRho + rho]++
      }
    }
  }
  // Non-maximum suppression in a 5° × 6 px window, then the strongest peaks.
  const minVotes = Math.max(12, Math.min(w, h) * 0.15)
  const peaks: Line[] = []
  for (let t = 0; t < nTheta; t++) {
    for (let r = 0; r < nRho; r++) {
      const v = acc[t * nRho + r]
      if (v < minVotes) continue
      let isMax = true
      for (let dt = -2; dt <= 2 && isMax; dt++) {
        for (let dr = -6; dr <= 6; dr++) {
          const tt = t + dt
          const rr = r + dr
          if (tt < 0 || tt >= nTheta || rr < 0 || rr >= nRho) continue
          if ((dt || dr) && acc[tt * nRho + rr] > v) {
            isMax = false
            break
          }
          // Ties: keep the first in scan order.
          if ((dt < 0 || (dt === 0 && dr < 0)) && acc[tt * nRho + rr] === v) {
            isMax = false
            break
          }
        }
      }
      if (isMax)
        peaks.push({
          theta: centre - FAMILY_HALF_RANGE + t,
          rho: r - diag,
          votes: v,
        })
    }
  }
  return peaks.sort((a, b) => b.votes - a.votes).slice(0, PEAKS_PER_FAMILY)
}

function intersect(a: Line, b: Line): Point | null {
  const ta = (a.theta * Math.PI) / 180
  const tb = (b.theta * Math.PI) / 180
  const det = Math.cos(ta) * Math.sin(tb) - Math.sin(ta) * Math.cos(tb)
  if (Math.abs(det) < 1e-6) return null
  return {
    x: (a.rho * Math.sin(tb) - b.rho * Math.sin(ta)) / det,
    y: (b.rho * Math.cos(ta) - a.rho * Math.cos(tb)) / det,
  }
}

/** y of a near-horizontal line at x, or x of a near-vertical line at y. */
function at(line: Line, coord: number, horizontal: boolean): number {
  const t = (line.theta * Math.PI) / 180
  return horizontal
    ? (line.rho - coord * Math.cos(t)) / Math.sin(t)
    : (line.rho - coord * Math.sin(t)) / Math.cos(t)
}

const dist = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y)

function area(c: Point[]): number {
  let s = 0
  for (let i = 0; i < c.length; i++) {
    const a = c[i]
    const b = c[(i + 1) % c.length]
    s += a.x * b.y - b.x * a.y
  }
  return Math.abs(s) / 2
}

/** Convex, with every inner angle between 60° and 120°. */
function wellShaped(c: Point[]): boolean {
  let sign = 0
  for (let i = 0; i < 4; i++) {
    const p = c[(i + 3) % 4]
    const q = c[i]
    const r = c[(i + 1) % 4]
    const ax = p.x - q.x
    const ay = p.y - q.y
    const bx = r.x - q.x
    const by = r.y - q.y
    const cross = ax * by - ay * bx
    const s = Math.sign(cross)
    if (s === 0 || (sign && s !== sign)) return false
    sign = s
    const angle =
      (Math.acos(
        (ax * bx + ay * by) / (Math.hypot(ax, ay) * Math.hypot(bx, by)),
      ) *
        180) /
      Math.PI
    if (angle < 60 || angle > 120) return false
  }
  return true
}

/** Share of points along a side with a strong edge whose gradient is normal to the side. */
function sideSupport(
  g: Gradient,
  w: number,
  h: number,
  threshold: number,
  a: Point,
  b: Point,
): number {
  const len = dist(a, b) || 1
  const nx = -(b.y - a.y) / len
  const ny = (b.x - a.x) / len
  let hits = 0
  for (let k = 0; k < SIDE_SAMPLES; k++) {
    const t = SIDE_END_SKIP + ((1 - 2 * SIDE_END_SKIP) * k) / (SIDE_SAMPLES - 1)
    const px = a.x + (b.x - a.x) * t
    const py = a.y + (b.y - a.y) * t
    for (const off of [0, -1, 1, -2, 2]) {
      const x = Math.round(px + nx * off)
      const y = Math.round(py + ny * off)
      if (x < 1 || y < 1 || x >= w - 1 || y >= h - 1) continue
      const i = y * w + x
      if (g.mag[i] <= threshold) continue
      const gl = Math.hypot(g.gx[i], g.gy[i]) || 1
      const cos = Math.abs((g.gx[i] * nx + g.gy[i] * ny) / gl)
      if (cos >= Math.cos((20 * Math.PI) / 180)) {
        hits++
        break
      }
    }
  }
  return hits / SIDE_SAMPLES
}

/**
 * Mean brightness just inside the side minus just outside it. A real card edge differs from
 * what is behind it; a printed text line used as a side has card colour on both sides (≈ 0).
 * Only the size counts, not the sign: a dark card in front of dark hair and light skin is
 * lighter than its background on one side and darker on the others.
 */
function sideContrast(
  gray: Float32Array,
  w: number,
  h: number,
  a: Point,
  b: Point,
): number {
  const len = dist(a, b) || 1
  const nx = -(b.y - a.y) / len // inward for corners in clockwise (TL, TR, BR, BL) order
  const ny = (b.x - a.x) / len
  let sum = 0
  let n = 0
  for (let k = 0; k < SIDE_SAMPLES; k++) {
    const t = SIDE_END_SKIP + ((1 - 2 * SIDE_END_SKIP) * k) / (SIDE_SAMPLES - 1)
    const px = a.x + (b.x - a.x) * t
    const py = a.y + (b.y - a.y) * t
    const ix = Math.round(px + nx * CONTRAST_OFFSET)
    const iy = Math.round(py + ny * CONTRAST_OFFSET)
    const ox = Math.round(px - nx * CONTRAST_OFFSET)
    const oy = Math.round(py - ny * CONTRAST_OFFSET)
    if (
      ix < 0 ||
      iy < 0 ||
      ix >= w ||
      iy >= h ||
      ox < 0 ||
      oy < 0 ||
      ox >= w ||
      oy >= h
    )
      continue
    sum += gray[iy * w + ix] - gray[oy * w + ox]
    n++
  }
  return n ? sum / n : 0
}

/**
 * Share of points with edge support on the side's line just past corner `b` (15% of its
 * length). A card's edge ends at its corner; a side that runs on is part of a bigger
 * rectangle, and the quad is a strip of print cut out of it.
 */
function runsOn(
  g: Gradient,
  w: number,
  h: number,
  threshold: number,
  a: Point,
  b: Point,
): boolean {
  const end = { x: b.x + (b.x - a.x) * 0.15, y: b.y + (b.y - a.y) * 0.15 }
  return sideSupport(g, w, h, threshold, b, end) >= 0.6
}

function inside(c: Point[], p: Point): boolean {
  let sign = 0
  for (let i = 0; i < 4; i++) {
    const a = c[i]
    const b = c[(i + 1) % 4]
    const s = Math.sign((b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x))
    if (s === 0) continue
    if (sign && s !== sign) return false
    sign = s
  }
  return true
}

/** Share of 8×8 tiles inside the quad with texture (print), for the card-likeness test. */
function texturedShare(
  g: Gradient,
  w: number,
  h: number,
  threshold: number,
  c: Point[],
) {
  const box = boundingBox(c)
  let tiles = 0
  let textured = 0
  for (
    let ty = Math.max(0, Math.floor(box.y));
    ty + TILE <= Math.min(h, box.y + box.h);
    ty += TILE
  ) {
    for (
      let tx = Math.max(0, Math.floor(box.x));
      tx + TILE <= Math.min(w, box.x + box.w);
      tx += TILE
    ) {
      if (!inside(c, { x: tx + TILE / 2, y: ty + TILE / 2 })) continue
      tiles++
      let edges = 0
      for (let y = ty; y < ty + TILE; y++) {
        for (let x = tx; x < tx + TILE; x++)
          if (g.mag[y * w + x] > threshold) edges++
      }
      if (edges >= TILE * TILE * 0.1) textured++
    }
  }
  return tiles ? textured / tiles : 0
}

/**
 * The best card quad in a gray image (`w × h`, about 320 px on the long side), or null.
 * `guide` (same coordinates) is where the card should be: a prior, not a requirement.
 */
export function detectQuad(
  gray: Float32Array,
  w: number,
  h: number,
  guide: Rect,
): Quad | null {
  const g = sobel(gray, w, h)
  const threshold = Math.max(40, percentile(g.mag, 0.9))
  const horizontals = family(g, w, h, threshold, 90)
  const verticals = family(g, w, h, threshold, 0)
  const minArea = MIN_AREA_SHARE * w * h
  const margin = 0.05 * Math.max(w, h) // corners may sit a little outside: "move back"

  let best: Quad | null = null
  for (let i = 0; i < horizontals.length; i++) {
    for (let j = i + 1; j < horizontals.length; j++) {
      let top = horizontals[i]
      let bottom = horizontals[j]
      if (at(top, w / 2, true) > at(bottom, w / 2, true))
        [top, bottom] = [bottom, top]
      for (let k = 0; k < verticals.length; k++) {
        for (let l = k + 1; l < verticals.length; l++) {
          let left = verticals[k]
          let right = verticals[l]
          if (at(left, h / 2, false) > at(right, h / 2, false))
            [left, right] = [right, left]
          const tl = intersect(top, left)
          const tr = intersect(top, right)
          const br = intersect(bottom, right)
          const bl = intersect(bottom, left)
          if (!tl || !tr || !br || !bl) continue
          const corners: [Point, Point, Point, Point] = [tl, tr, br, bl]
          if (
            corners.some(
              (p) =>
                p.x < -margin ||
                p.y < -margin ||
                p.x > w + margin ||
                p.y > h + margin,
            )
          )
            continue
          if (!wellShaped(corners) || area(corners) < minArea) continue

          const aspect =
            (dist(tl, tr) + dist(bl, br)) / (dist(tl, bl) + dist(tr, br))
          const landscapeDev = Math.abs(aspect - ID1_ASPECT) / ID1_ASPECT
          const portraitDev = Math.abs(aspect - 1 / ID1_ASPECT) * ID1_ASPECT
          const portrait = portraitDev < landscapeDev
          const dev = Math.min(landscapeDev, portraitDev)
          if (dev > ASPECT_TOLERANCE) continue

          const support: [number, number, number, number] = [
            sideSupport(g, w, h, threshold, tl, tr),
            sideSupport(g, w, h, threshold, tr, br),
            sideSupport(g, w, h, threshold, br, bl),
            sideSupport(g, w, h, threshold, bl, tl),
          ]
          const sorted = [...support].sort((a, b) => a - b)
          if (sorted[0] < 0.35 || sorted[1] < 0.6) continue

          const contrast = [
            sideContrast(gray, w, h, tl, tr),
            sideContrast(gray, w, h, tr, br),
            sideContrast(gray, w, h, br, bl),
            sideContrast(gray, w, h, bl, tl),
          ]
          if (contrast.some((c) => Math.abs(c) < MIN_SIDE_CONTRAST)) continue
          const ends = [
            [tl, tr],
            [tr, tl],
            [tr, br],
            [br, tr],
            [br, bl],
            [bl, br],
            [bl, tl],
            [tl, bl],
          ].filter(([a, b]) => runsOn(g, w, h, threshold, a, b)).length
          if (ends >= 2) continue

          const mean = (support[0] + support[1] + support[2] + support[3]) / 4
          const score =
            mean *
            (1 - dev / ASPECT_TOLERANCE) *
            (0.5 + 0.5 * iou(boundingBox(corners), guide))
          if (score < MIN_SCORE || (best && score <= best.score)) continue
          best = { corners, support, score, portrait, textured: 0 }
        }
      }
    }
  }
  if (!best) return null
  // Card-likeness: a blank rectangle (a door, a screen's bezel) has no print inside.
  best.textured = texturedShare(g, w, h, threshold, best.corners)
  return best.textured >= TEXTURED_RANGE[0] &&
    best.textured <= TEXTURED_RANGE[1]
    ? best
    : null
}

/**
 * Card-likeness: a blank rectangle falls below. The upper end was 0.7, which rejected every
 * printed card at guide size (they measure 0.8–1.0); only near-solid texture is refused now.
 */
export const TEXTURED_RANGE: [number, number] = [0.1, 0.98]
