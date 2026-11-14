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
      return "Place your ID card inside the frame."
    case "wrong_side":
      return side === "front"
        ? "This is the back of the card. Turn it over."
        : "This is the front of the card. Turn it over."
    case "rotate_card":
      return "Turn the card so the long side is level."
    case "too_dark":
      return "Too dark. Move to a brighter place."
    case "too_bright":
      return "Too bright. Move away from direct light."
    case "move_back":
      return "Move back a little. The whole card must fit inside the frame."
    case "move_closer":
      return "Move closer."
    case "move_into_frame":
      return "Move the card into the frame."
    case "straighten_card":
      return "Straighten the card."
    case "hold_flat":
      return "Hold the phone flat above the card."
    case "glare":
      return "Glare on the card. Tilt it slightly away from the light."
    case "covered":
      return "Keep your fingers off the card."
    case "hold_still":
      return "Hold still."
    case "not_sharp":
      return "Not sharp yet. Hold steady and let the camera focus."
  }
}

export const CARD_THRESHOLDS = {
  // The card must sit inside the on-screen rectangle and roughly fill it.
  minFill: 0.8, // card width / rectangle width
  maxFill: 1.05,
  guideMargin: 0.05, // how far a corner may lie outside the rectangle, / rectangle width
  edgeMargin: 0.03, // a corner this close to the frame edge: the card is cut off
  maxRotationDeg: 8,
  maxPerspective: 0.1, // max |ln(top/bottom)|, |ln(left/right)|
  maxMotion: 0.015, // max corner movement per sample / card width
  minSharpness: 9, // normalised Tenengrad at 10 px/mm (cardQuality)
  darkMedian: 70,
  darkShadows: 0.2,
  brightHighlights: 0.15,
  lowSpread: 60,
  coveredSide: 0.5, // one side's edge support below this while the others are ≥ 0.7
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

/** Corners across samples, by index (TL, TR, BR, BL). */
export class CardTracker {
  private history: (Point[] | null)[] = []
  private coveredRun = 0

  /** `quad` in sample coordinates; `scale` maps them to frame pixels. */
  push(
    quad: Quad | null,
    scale: number,
    frame: { w: number; h: number },
    guide: Rect,
  ): CardTrack {
    const corners = quad
      ? quad.corners.map((p) => ({ x: p.x * scale, y: p.y * scale }))
      : null
    const previous = this.history[this.history.length - 1] ?? null
    this.history.push(corners)
    if (this.history.length > 4) this.history.shift()
    const seen = this.history.filter(Boolean).length
    const present = seen >= 3 && corners !== null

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
    if (!present || !corners || !quad) {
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
    const nearEdge = corners.some(
      (p) =>
        p.x < m * frame.w ||
        p.y < m * frame.h ||
        p.x > (1 - m) * frame.w ||
        p.y > (1 - m) * frame.h,
    )
    const motion = previous
      ? Math.max(...corners.map((p, i) => len(p, previous[i]))) / widthPx
      : 0
    const sorted = [...quad.support].sort((a, b) => a - b)
    const coveredNow =
      sorted[0] < CARD_THRESHOLDS.coveredSide && sorted[1] >= 0.7
    this.coveredRun = coveredNow ? this.coveredRun + 1 : 0

    return {
      present: true,
      quad: corners,
      portrait: quad.portrait,
      cardLike:
        quad.textured >= TEXTURED_RANGE[0] &&
        quad.textured <= TEXTURED_RANGE[1],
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
 * The highest-priority hint, or null when the frame is good to capture. `active` is the hint
 * shown now: its own limit is relaxed by 10% (hysteresis), so the pill does not flicker on a
 * value sitting at the limit.
 */
export function cardHint(
  t: CardTrack,
  q: CardQuality | null,
  wrongSide: boolean,
  active: CardHint | null,
): CardHint | null {
  const T = CARD_THRESHOLDS
  const over = (hint: CardHint, value: number, limit: number) =>
    value > (active === hint ? limit * 0.9 : limit)
  const under = (hint: CardHint, value: number, limit: number) =>
    value < (active === hint ? limit * 1.1 : limit)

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
  if (under("move_closer", t.fill, T.minFill)) return "move_closer"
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
