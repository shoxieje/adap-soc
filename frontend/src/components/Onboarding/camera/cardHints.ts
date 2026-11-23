// CAP-2 (D-033): which single hint the card step shows, from the tracked quad and the card
// quality. Fixed templates, never an LLM. The thresholds are initial guesses: UX settings to
// tune with the dev overlay on real phones and webcams, not `thresholds.yaml`.

import type { Quad } from "./cardDetect"
import { TEXTURED_RANGE } from "./cardDetect"
import type { CardQuality } from "./cardQuality"
import type { Point, Rect } from "./pixels"

export type CardHint =
  | "no_card"
  | "wrong_side"
  | "rotate_card"
  | "too_dark"
  | "too_bright"
  | "move_back"
  | "move_closer"
  | "move_into_frame"
  | "straighten_card"
  | "hold_flat"
  | "glare"
  | "covered"
  | "hold_still"
  | "not_sharp"

export type CardSide = "front" | "back"

export function cardHintText(hint: CardHint, side: CardSide): string {
  switch (hint) {
    case "no_card":
      return "Đặt căn cước vào trong khung."
    case "wrong_side":
      return side === "front"
        ? "Đây là mặt sau. Lật thẻ lại."
        : "Đây là mặt trước. Lật thẻ lại."
    case "rotate_card":
      return "Xoay thẻ để cạnh dài nằm ngang."
    case "too_dark":
      return "Tối quá. Ra chỗ sáng hơn."
    case "too_bright":
      return "Sáng quá. Tránh ánh sáng chiếu thẳng."
    case "move_back":
      return "Lùi ra một chút để cả thẻ nằm trong khung."
    case "move_closer":
      return "Lại gần hơn."
    case "move_into_frame":
      return "Đưa thẻ vào khung."
    case "straighten_card":
      return "Đặt thẻ cho thẳng."
    case "hold_flat":
      return "Giữ điện thoại song song với thẻ."
    case "glare":
      return "Thẻ bị lóa. Nghiêng nhẹ tránh đèn."
    case "covered":
      return "Không để ngón tay che thẻ."
    case "hold_still":
      return "Giữ yên."
    case "not_sharp":
      return "Chưa nét. Giữ yên để camera lấy nét."
  }
}

// Two sets of limits (hysteresis): a frame must meet ENTER to start the capture window, and
// keeps it while it meets STAY. A hand that trembles at a limit no longer flips the screen.
// Initial values from the auto-capture review (2026-11-22); tune on real phones and webcams.
export const CARD_THRESHOLDS = {
  minFill: 0.7, // card width / rectangle width
  maxFill: 1.15,
  guideMargin: 0.08, // how far a corner may lie outside the rectangle, / rectangle width
  edgeMargin: 0.02, // a corner this close to the visible edge: the card is cut off
  maxRotationDeg: 10,
  maxPerspective: 0.15, // max |ln(top/bottom)|, |ln(left/right)|
  maxMotion: 0.04, // mean corner movement per sample (smoothed) / card width
  minSharpness: 9, // normalised Tenengrad at 10 px/mm (cardQuality)
  minPxPerMm: 4, // below this the camera cannot resolve the text (a 720p webcam gives ~5)
  darkMedian: 70,
  darkShadows: 0.2,
  brightHighlights: 0.15,
  lowSpread: 60,
  coveredSide: 0.5, // one side's edge support below this while the others are ≥ 0.7
}
export const CARD_STAY: Partial<typeof CARD_THRESHOLDS> = {
  minFill: 0.65,
  maxFill: 1.2,
  guideMargin: 0.12,
  maxRotationDeg: 14,
  maxPerspective: 0.2,
  maxMotion: 0.06,
  minSharpness: 7,
}

/** Track measures in frame pixels (the full-resolution video frame). */
export interface CardTrack {
  present: boolean // a quad in ≥ 3 of the last 4 samples
  quad: Point[] | null // latest, frame pixels
  portrait: boolean
  cardLike: boolean
  widthPx: number
  fill: number // card width / rectangle width
  nearEdge: boolean
  outside: number // furthest any corner lies outside the rectangle, / rectangle width
  rotationDeg: number
  perspective: number
  motion: number
  covered: boolean
}

const len = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y)
const SMOOTHING = 0.5 // weight of the newest corners

/** Corners across samples, by index (TL, TR, BR, BL). */
export class CardTracker {
  private history: (Point[] | null)[] = []
  private smooth: Point[] | null = null
  private portrait = false
  private textured = 0
  private coveredRun = 0

  /** `quad` in sample coordinates; `scale` maps them to frame pixels. */
  /**
   * `quad` in sample coordinates; a sample point p is `offset + p × scale` in frame pixels.
   * `frame` is the part of the video the person can see (object-cover crops the rest): a
   * corner near its edge means the card is cut off on screen.
   */
  push(
    quad: Quad | null,
    scale: number,
    frame: { x?: number; y?: number; w: number; h: number },
    guide: Rect,
    offset: Point = { x: 0, y: 0 },
  ): CardTrack {
    const raw = quad
      ? quad.corners.map((p) => ({
          x: offset.x + p.x * scale,
          y: offset.y + p.y * scale,
        }))
      : null
    this.history.push(raw)
    if (this.history.length > 4) this.history.shift()
    const seen = this.history.filter(Boolean).length
    // One missed detection does not drop the card: the smoothed corners carry it over.
    const present = seen >= 3 && (raw !== null || this.smooth !== null)
    const previous = this.smooth
    // Exponential smoothing of the corners: detector jitter (1 px, 1°) no longer reads as
    // the hand moving.
    if (raw)
      this.smooth = this.smooth
        ? raw.map((p, i) => ({
            x:
              SMOOTHING * p.x + (1 - SMOOTHING) * (this.smooth as Point[])[i].x,
            y:
              SMOOTHING * p.y + (1 - SMOOTHING) * (this.smooth as Point[])[i].y,
          }))
        : raw
    else if (seen < 3) this.smooth = null
    const corners = present ? this.smooth : raw

    const empty: CardTrack = {
      present: false,
      quad: corners,
      portrait: false,
      cardLike: false,
      widthPx: 0,
      fill: 0,
      nearEdge: false,
      outside: 0,
      rotationDeg: 0,
      perspective: 0,
      motion: 0,
      covered: false,
    }
    if (!present || !corners) {
      this.coveredRun = 0
      return empty
    }

    const [tl, tr, br, bl] = corners
    const top = len(tl, tr)
    const bottom = len(bl, br)
    const left = len(tl, bl)
    const right = len(tr, br)
    const widthPx = (top + bottom) / 2
    const m = CARD_THRESHOLDS.edgeMargin
    const fx = frame.x ?? 0
    const fy = frame.y ?? 0
    const nearEdge = corners.some(
      (p) =>
        p.x < fx + m * frame.w ||
        p.y < fy + m * frame.h ||
        p.x > fx + (1 - m) * frame.w ||
        p.y > fy + (1 - m) * frame.h,
    )
    const motion = previous
      ? corners.reduce((sum, p, i) => sum + len(p, previous[i]), 0) /
        4 /
        widthPx
      : 0
    const sorted = quad ? [...quad.support].sort((a, b) => a - b) : null
    const coveredNow =
      !!sorted && sorted[0] < CARD_THRESHOLDS.coveredSide && sorted[1] >= 0.7
    this.coveredRun = coveredNow ? this.coveredRun + 1 : 0
    if (quad) {
      this.portrait = quad.portrait
      this.textured = quad.textured
    }

    return {
      present: true,
      quad: corners,
      portrait: this.portrait,
      cardLike:
        this.textured >= TEXTURED_RANGE[0] &&
        this.textured <= TEXTURED_RANGE[1],
      widthPx,
      fill: widthPx / guide.w,
      nearEdge,
      outside:
        Math.max(
          0,
          ...corners.map((p) =>
            Math.max(
              guide.x - p.x,
              p.x - (guide.x + guide.w),
              guide.y - p.y,
              p.y - (guide.y + guide.h),
            ),
          ),
        ) / guide.w,
      rotationDeg: (Math.atan2(tr.y - tl.y, tr.x - tl.x) * 180) / Math.PI,
      perspective: Math.max(
        Math.abs(Math.log(top / bottom)),
        Math.abs(Math.log(left / right)),
      ),
      motion,
      covered: this.coveredRun >= 3,
    }
  }
}

/**
 * The highest-priority hint, or null when the frame is good to capture. `ready` is true while
 * the previous sample was good: the looser STAY limits apply then (hysteresis), so a capture
 * window is not broken by a value wobbling at the limit.
 */
export function cardHint(
  t: CardTrack,
  q: CardQuality | null,
  wrongSide: boolean,
  ready: boolean,
): CardHint | null {
  const T = ready ? { ...CARD_THRESHOLDS, ...CARD_STAY } : CARD_THRESHOLDS
  const over = (_hint: CardHint, value: number, limit: number) => value > limit
  const under = (_hint: CardHint, value: number, limit: number) => value < limit

  if (!t.present || !t.cardLike) return "no_card"
  if (wrongSide) return "wrong_side"
  if (t.portrait) return "rotate_card"
  if (
    q &&
    (under("too_dark", q.exposure.median, T.darkMedian) ||
      over("too_dark", q.exposure.shadows, T.darkShadows))
  )
    return "too_dark"
  if (
    q &&
    !q.glare &&
    over("too_bright", q.exposure.highlights, T.brightHighlights)
  )
    return "too_bright"
  if (t.nearEdge || over("move_back", t.fill, T.maxFill)) return "move_back"
  if (
    under("move_closer", t.fill, T.minFill) ||
    t.widthPx / 85.6 < T.minPxPerMm
  )
    return "move_closer"
  if (over("move_into_frame", t.outside, T.guideMargin))
    return "move_into_frame"
  if (over("straighten_card", Math.abs(t.rotationDeg), T.maxRotationDeg))
    return "straighten_card"
  if (over("hold_flat", t.perspective, T.maxPerspective)) return "hold_flat"
  if (q?.glare) return "glare"
  if (t.covered) return "covered"
  if (over("hold_still", t.motion, T.maxMotion)) return "hold_still"
  if (
    q &&
    (under("not_sharp", q.sharpness, T.minSharpness) ||
      q.exposure.spread < T.lowSpread)
  )
    return "not_sharp"
  return null
}

/** Best-frame score within a window of good samples (higher is better). */
export function frameScore(t: CardTrack, q: CardQuality): number {
  const T = CARD_THRESHOLDS
  const clip = (v: number) => Math.max(0, Math.min(1, v))
  return (
    0.55 * clip(q.sharpness / (2 * T.minSharpness)) +
    0.15 * clip(t.fill) +
    0.15 * clip(1 - t.motion / T.maxMotion) +
    0.1 * clip(1 - t.perspective / T.maxPerspective) +
    0.05 * (q.exposure.shadows < 0.05 && q.exposure.highlights < 0.05 ? 1 : 0)
  )
}
