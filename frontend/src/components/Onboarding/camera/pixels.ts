// Pixel statistics shared by the card and selfie hints. GUIDANCE ONLY (D-033): nothing here
// is uploaded or becomes a check; the server decides on the captured image.

export interface Rect {
  x: number
  y: number
  w: number
  h: number
}

export interface Point {
  x: number
  y: number
}

/** Luma (BT.601) of an RGBA buffer. */
export function toGray(rgba: Uint8ClampedArray): Float32Array {
  const gray = new Float32Array(rgba.length / 4)
  for (let i = 0; i < gray.length; i++) {
    gray[i] =
      0.299 * rgba[i * 4] + 0.587 * rgba[i * 4 + 1] + 0.114 * rgba[i * 4 + 2]
  }
  return gray
}

/** min(R, G, B) per pixel: white glare is bright in every channel, a white card field is not always. */
export function toMinChannel(rgba: Uint8ClampedArray): Float32Array {
  const out = new Float32Array(rgba.length / 4)
  for (let i = 0; i < out.length; i++) {
    out[i] = Math.min(rgba[i * 4], rgba[i * 4 + 1], rgba[i * 4 + 2])
  }
  return out
}

export interface Gradient {
  gx: Float32Array
  gy: Float32Array
  mag: Float32Array // |gx| + |gy|
}

/** 3×3 Sobel. Border pixels are 0. */
export function sobel(gray: Float32Array, w: number, h: number): Gradient {
  const gx = new Float32Array(w * h)
  const gy = new Float32Array(w * h)
  const mag = new Float32Array(w * h)
  for (let y = 1; y < h - 1; y++) {
    for (let x = 1; x < w - 1; x++) {
      const i = y * w + x
      const a = gray[i - w - 1]
      const b = gray[i - w]
      const c = gray[i - w + 1]
      const d = gray[i - 1]
      const f = gray[i + 1]
      const g = gray[i + w - 1]
      const k = gray[i + w]
      const l = gray[i + w + 1]
      const sx = c + 2 * f + l - (a + 2 * d + g)
      const sy = g + 2 * k + l - (a + 2 * b + c)
      gx[i] = sx
      gy[i] = sy
      mag[i] = Math.abs(sx) + Math.abs(sy)
    }
  }
  return { gx, gy, mag }
}

/**
 * Normalised Tenengrad: mean(gx² + gy²) / variance. Dividing by the variance removes exposure
 * and contrast, so the number says how sharp the edges are, not how bright the patch is.
 */
export function tenengrad(gray: Float32Array, w: number, h: number): number {
  if (w < 3 || h < 3) return 0
  let sum = 0
  let sq = 0
  for (let i = 0; i < gray.length; i++) {
    sum += gray[i]
    sq += gray[i] * gray[i]
  }
  const mean = sum / gray.length
  const variance = sq / gray.length - mean * mean
  const { gx, gy } = sobel(gray, w, h)
  let energy = 0
  const n = (w - 2) * (h - 2)
  for (let y = 1; y < h - 1; y++) {
    for (let x = 1; x < w - 1; x++) {
      const i = y * w + x
      energy += gx[i] * gx[i] + gy[i] * gy[i]
    }
  }
  return energy / n / (variance + 1) // +1: a flat patch scores 0, not infinity
}

/**
 * The blur effect of Crété-Roffet et al. (2007), as scikit-image's `blur_effect`: blur the patch
 * again (an 11-px box filter along each axis) and see how much of its pixel-to-pixel variation
 * that removes. A sharp patch loses most of it, a blurred one little. 0 = sharp, 1 = blurred.
 * Unlike a gradient-over-variance score it does not depend on how much print the patch holds.
 */
export function blurEffect(gray: Float32Array, w: number, h: number): number {
  const SIZE = 11
  const half = Math.floor(SIZE / 2)
  let worst = 0
  for (const horizontal of [true, false]) {
    const [n, m] = horizontal ? [h, w] : [w, h] // n lines of m pixels
    const at = (line: number, k: number) =>
      horizontal ? gray[line * w + k] : gray[k * w + line]
    let total = 0
    let kept = 0
    for (let line = 0; line < n; line++) {
      // Box filter along the line (edges clamped), then compare neighbour differences.
      const box = new Float32Array(m)
      for (let k = 0; k < m; k++) {
        let sum = 0
        for (let d = -half; d <= half; d++)
          sum += at(line, Math.min(m - 1, Math.max(0, k + d)))
        box[k] = sum / SIZE
      }
      for (let k = 1; k < m; k++) {
        const df = Math.abs(at(line, k) - at(line, k - 1))
        const db = Math.abs(box[k] - box[k - 1])
        total += df
        kept += Math.max(0, df - db)
      }
    }
    if (total > 0) worst = Math.max(worst, (total - kept) / total)
  }
  return worst
}

/** The p-th percentile (0-1) of the values, by sorting a copy. */
export function percentile(values: ArrayLike<number>, p: number): number {
  if (values.length === 0) return 0
  const sorted = Float32Array.from(values).sort()
  const i = Math.min(
    sorted.length - 1,
    Math.max(0, Math.round(p * (sorted.length - 1))),
  )
  return sorted[i]
}

export interface Exposure {
  shadows: number // share of pixels ≤ 16
  highlights: number // share ≥ 250
  median: number
  spread: number // p99 − p1
}

export function exposure(values: ArrayLike<number>): Exposure {
  const hist = new Uint32Array(256)
  for (let i = 0; i < values.length; i++) {
    hist[Math.max(0, Math.min(255, Math.round(values[i])))]++
  }
  const n = values.length || 1
  const at = (q: number) => {
    let acc = 0
    for (let v = 0; v < 256; v++) {
      acc += hist[v]
      if (acc >= q * n) return v
    }
    return 255
  }
  let shadows = 0
  for (let v = 0; v <= 16; v++) shadows += hist[v]
  let highlights = 0
  for (let v = 250; v < 256; v++) highlights += hist[v]
  return {
    shadows: shadows / n,
    highlights: highlights / n,
    median: at(0.5),
    spread: at(0.99) - at(0.01),
  }
}

export interface Blob {
  area: number
  box: Rect
}

/** 4-connected components of a binary mask. */
export function components(mask: Uint8Array, w: number, h: number): Blob[] {
  const seen = new Uint8Array(w * h)
  const stack: number[] = []
  const blobs: Blob[] = []
  for (let start = 0; start < mask.length; start++) {
    if (!mask[start] || seen[start]) continue
    let area = 0
    let minX = w
    let minY = h
    let maxX = 0
    let maxY = 0
    stack.push(start)
    seen[start] = 1
    while (stack.length) {
      const i = stack.pop()!
      const x = i % w
      const y = (i - x) / w
      area++
      minX = Math.min(minX, x)
      maxX = Math.max(maxX, x)
      minY = Math.min(minY, y)
      maxY = Math.max(maxY, y)
      for (const j of [i - 1, i + 1, i - w, i + w]) {
        if (j < 0 || j >= mask.length || seen[j] || !mask[j]) continue
        if ((j === i - 1 && x === 0) || (j === i + 1 && x === w - 1)) continue
        seen[j] = 1
        stack.push(j)
      }
    }
    blobs.push({
      area,
      box: { x: minX, y: minY, w: maxX - minX + 1, h: maxY - minY + 1 },
    })
  }
  return blobs
}

/** Overlap area of two rects. */
export function overlap(a: Rect, b: Rect): number {
  const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)
  const h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y)
  return w > 0 && h > 0 ? w * h : 0
}

export function iou(a: Rect, b: Rect): number {
  const i = overlap(a, b)
  return i / (a.w * a.h + b.w * b.h - i || 1)
}

export function boundingBox(points: Point[]): Rect {
  let minX = Number.POSITIVE_INFINITY
  let minY = Number.POSITIVE_INFINITY
  let maxX = Number.NEGATIVE_INFINITY
  let maxY = Number.NEGATIVE_INFINITY
  for (const p of points) {
    minX = Math.min(minX, p.x)
    minY = Math.min(minY, p.y)
    maxX = Math.max(maxX, p.x)
    maxY = Math.max(maxY, p.y)
  }
  return { x: minX, y: minY, w: maxX - minX, h: maxY - minY }
}
