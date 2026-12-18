// CAP-2 (D-033): which single hint the card step shows, from the tracked quad and the card
// quality. Fixed templates, never an LLM. The thresholds are initial guesses: UX settings to
// tune with the dev overlay on real phones and webcams, not `thresholds.yaml`.

import { tx } from "@/lib/i18n"
import type { Quad } from "./cardDetect"
import type { CardQuality } from "./cardQuality"
import type { Point, Rect } from "./pixels"

export type CardHint =
  | "no_card"
  | "wrong_side"
  | "rotate_card"
  | "too_dark"
  | "move_back"
  | "move_closer"
  | "move_into_frame"
  | "hold_flat"
  | "glare"
  | "hold_still"
  | "not_sharp"

export type CardSide = "front" | "back"

export function cardHintText(hint: CardHint, side: CardSide): string {
  switch (hint) {
    case "no_card":
      return tx(
        "Place your ID card in the frame.",
        "Đặt căn cước vào trong khung.",
      )
    case "wrong_side":
      return side === "front"
        ? tx(
            "That's the back. Flip the card over.",
            "Đây là mặt sau. Lật thẻ lại.",
          )
        : tx(
            "That's the front. Flip the card over.",
            "Đây là mặt trước. Lật thẻ lại.",
          )
    case "rotate_card":
      return tx(
        "Hold the card horizontally.",
        "Xoay thẻ để cạnh dài nằm ngang.",
      )
    case "too_dark":
      return tx("Too dark. Move to better light.", "Tối quá. Ra chỗ sáng hơn.")
    case "move_back":
      return tx(
        "Move back so the whole card fits.",
        "Lùi ra một chút để cả thẻ nằm trong khung.",
      )
    case "move_closer":
      return tx("Move closer.", "Lại gần hơn.")
    case "move_into_frame":
      return tx("Center the card in the frame.", "Đưa thẻ vào khung.")
    case "hold_flat":
      return tx(
        "Hold the card flat to the camera.",
        "Giữ thẻ song song với camera.",
      )
    case "glare":
      return tx(
        "Glare detected. Tilt slightly away from light.",
        "Thẻ bị lóa. Nghiêng nhẹ tránh đèn.",
      )
    case "hold_still":
      return tx("Hold still.", "Giữ yên.")
    case "not_sharp":
      return tx(
        "Blurry. Hold still to focus.",
        "Chưa nét. Giữ yên để camera lấy nét.",
      )
  }
}

// Few gates, as capture SDKs have them: the card is there, inside the rectangle, big enough to
// read, steady, sharp, and no glare on the print. Tilt and rotation are not gates: the card is
// straightened before it is measured, and the server's quality gate (#1) has the last word.
// Two sets of limits (hysteresis): a frame must meet ENTER to start the capture window, and
// keeps it while it meets STAY. Initial values; tune with the dev log on real webcams.
export const CARD_THRESHOLDS = {
  minFill: 0.6, // card width / rectangle width
  maxFill: 1.2,
  guideMargin: 0.15, // how far a corner may lie outside the rectangle, / rectangle width
  edgeMargin: 0.01, // a corner this close to the visible edge: the card is cut off
  maxPerspective: 0.35, // max |ln(top/bottom)|, |ln(left/right)|: only a strong slant
  maxMotion: 0.05, // mean corner movement per sample (smoothed) / card width
  // 1 − blur effect (cardQuality). On 211 real ID photos (DocCornerDataset test split):
  // 95% of the photos read ≥ 0.45; blurred by σ 0.3 mm, half read < 0.38; by 0.6 mm, 90% < 0.44.
  minSharpness: 0.4,
  // A 720p laptop webcam cannot give more: at 25–30 cm (closer is out of focus) the card spans
  // 300–330 px, 3.5–3.9 px/mm (Shox's clip, 2026-11-23). The server's quality gate decides.
  minPxPerMm: 3,
  // Too dark: a dim card AND little range between its print and its ground. A navy card in
  // good light has a median near 48 but a spread near 200 (Shox's clip): dark, not underexposed.
  darkMedian: 60,
  darkSpread: 80,
}
export const CARD_STAY: Partial<typeof CARD_THRESHOLDS> = {
  minFill: 0.55,
  maxFill: 1.25,
  guideMargin: 0.2,
  maxPerspective: 0.4,
  maxMotion: 0.08,
  minSharpness: 0.35,
}

/** Track measures in frame pixels (the full-resolution video frame). */
export interface CardTrack {
  present: boolean // a card found in ≥ 2 of the last 3 samples
  quad: Point[] | null // smoothed, frame pixels
  portrait: boolean
  widthPx: number
  fill: number // card width / rectangle width
  nearEdge: boolean
  outside: number // furthest any corner lies outside the rectangle, / rectangle width
  perspective: number
  motion: number
}

const len = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y)
const SMOOTHING = 0.5 // weight of the newest corners

/** Corners across samples, by index (TL, TR, BR, BL). */
export class CardTracker {
  private history: boolean[] = []
  private smooth: Point[] | null = null

  /**
   * `quad` in sample coordinates; a sample point p is `offset + p × scale` in frame pixels.
   * `frame` is the part of the video the person can see (object-cover crops the rest): a
   * corner near its edge means the card is cut off on screen.
   */
  push(
    quad: Pick<Quad, "corners"> | { corners: Point[] } | null,
    scale: number,
    frame: { x?: number; y?: number; w: number; h: number },
    guide: Rect,
    offset: Point = { x: 0, y: 0 },
  ): CardTrack {
    this.history.push(quad !== null)
    if (this.history.length > 3) this.history.shift()
    const present = this.history.filter(Boolean).length >= 2
    const raw = quad
      ? quad.corners.map((p) => ({
          x: offset.x + p.x * scale,
          y: offset.y + p.y * scale,
        }))
      : null
    const previous = this.smooth
    // Exponential smoothing of the corners: detector jitter no longer reads as the hand moving.
    // One missed sample keeps the last corners.
    if (raw)
      this.smooth = previous
        ? raw.map((p, i) => ({
            x: SMOOTHING * p.x + (1 - SMOOTHING) * previous[i].x,
            y: SMOOTHING * p.y + (1 - SMOOTHING) * previous[i].y,
          }))
        : raw
    if (!present) this.smooth = null
    const corners = this.smooth

    if (!present || !corners)
      return {
        present: false,
        quad: null,
        portrait: false,
        widthPx: 0,
        fill: 0,
        nearEdge: false,
        outside: 0,
        perspective: 0,
        motion: 0,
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
    return {
      present: true,
      quad: corners,
      portrait: (top + bottom) / (left + right) < 1,
      widthPx,
      fill: widthPx / guide.w,
      nearEdge: corners.some(
        (p) =>
          p.x < fx + m * frame.w ||
          p.y < fy + m * frame.h ||
          p.x > fx + (1 - m) * frame.w ||
          p.y > fy + (1 - m) * frame.h,
      ),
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
      perspective: Math.max(
        Math.abs(Math.log(top / bottom)),
        Math.abs(Math.log(left / right)),
      ),
      motion: previous
        ? corners.reduce((sum, p, i) => sum + len(p, previous[i]), 0) /
          4 /
          widthPx
        : 0,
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
  if (!t.present) return "no_card"
  if (wrongSide) return "wrong_side"
  if (t.portrait) return "rotate_card"
  if (t.nearEdge || t.fill > T.maxFill) return "move_back"
  if (t.fill < T.minFill || t.widthPx / 85.6 < T.minPxPerMm)
    return "move_closer"
  if (t.outside > T.guideMargin) return "move_into_frame"
  if (t.perspective > T.maxPerspective) return "hold_flat"
  if (q && q.exposure.median < T.darkMedian && q.exposure.spread < T.darkSpread)
    return "too_dark"
  if (q?.glare) return "glare"
  if (t.motion > T.maxMotion) return "hold_still"
  if (q && q.sharpness < T.minSharpness) return "not_sharp"
  return null
}
