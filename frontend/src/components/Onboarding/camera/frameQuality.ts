// CAP-2 (D-033): live capture hints from pixel statistics. GUIDANCE ONLY: these numbers help
// the applicant frame the shot and never become a check or reach the policy. The server
// quality gate (#1) decides on the captured image.
//
// TODO(Lead): these are v0 checks (whole-area averages). Replace with:
// - Card detection: find the card's four corners each sample (docuSnap ID-1 mode, A-011,
//   or a small YOLO / quad detector). Gives fill ratio ("move closer"), position ("move
//   left / right"), tilt from the corner trapezoid ("hold the phone flat"), and stability
//   by tracking corners instead of the mean pixel change.
// - Side check: front vs back (portrait region vs chip / QR), so the wrong side is caught
//   before capture.
// - Focus on the text: measure sharpness (Tenengrad or Laplacian) on the field regions of
//   the detected card, normalised by resolution, not on the whole outline.
// - Glare where it matters: bright blobs over the portrait or text fields, not a global
//   ratio of near-white pixels.
// - Exposure from the histogram (clipped shadows / highlights), not the mean brightness.
// - Occlusion: a finger or object over a field (text-region coverage).

export type CaptureKind = "card" | "selfie"

export interface Rect {
  x: number
  y: number
  w: number
  h: number
}

const ID1_RATIO = 85.6 / 54 // CCCD is an ID-1 card
const OVAL_RATIO = 0.75 // width / height of the face oval

export const CARD_CORNER = 3.18 / 85.6 // ID-1 corner radius, as a share of the width
const CARD_MAX_WIDTH = 480 // px on screen: on a laptop the card sits in the frame, not over it

/**
 * The guide shape on screen, centred in a `width` x `height` viewport: a card-sized
 * rectangle, or a face oval whose height is `ovalShare` of the viewport (the selfie
 * sequence changes it: small for "far", large for "closer").
 */
export function guideRect(
  kind: CaptureKind,
  width: number,
  height: number,
  ovalShare = 0.55,
): Rect {
  let w: number
  let h: number
  if (kind === "card") {
    w = Math.min(width * 0.7, CARD_MAX_WIDTH)
    h = w / ID1_RATIO
    if (h > height * 0.45) {
      h = height * 0.45
      w = h * ID1_RATIO
    }
  } else {
    h = height * ovalShare
    w = h * OVAL_RATIO
    if (w > width * 0.8) {
      w = width * 0.8
      h = w / OVAL_RATIO
    }
  }
  return { x: (width - w) / 2, y: (height - h) / 2, w, h }
}

/**
 * A screen rect mapped to video pixels, for a video drawn with `object-fit: cover` in a
 * `cw` x `ch` viewport. Cover scales the video about its centre, so a centred rect stays
 * centred; mirroring does not change it.
 */
export function toVideoRect(
  r: Rect,
  cw: number,
  ch: number,
  vw: number,
  vh: number,
): Rect {
  const scale = Math.max(cw / vw, ch / vh)
  const x = Math.max(0, vw / 2 - (cw / 2 - r.x) / scale)
  const y = Math.max(0, vh / 2 - (ch / 2 - r.y) / scale)
  return {
    x,
    y,
    w: Math.min(vw - x, r.w / scale),
    h: Math.min(vh - y, r.h / scale),
  }
}

/** `r` grown by `margin` on each side, clamped to the frame. */
export function expandRect(
  r: Rect,
  margin: number,
  width: number,
  height: number,
): Rect {
  const x = Math.max(0, r.x - r.w * margin)
  const y = Math.max(0, r.y - r.h * margin)
  return {
    x,
    y,
    w: Math.min(width, r.x + r.w * (1 + margin)) - x,
    h: Math.min(height, r.y + r.h * (1 + margin)) - y,
  }
}

export interface FrameMetrics {
  brightness: number // mean luma, 0-255
  glareRatio: number // share of near-white pixels
  sharpness: number // variance of the Laplacian
  motion: number // mean absolute luma change since the previous sample
}

// Initial guesses, measured on a 240 px wide sample of the guide area. Tune on real phones
// and webcams with the dev overlay; they are UX settings, not `thresholds.yaml`.
export const HINT_THRESHOLDS = {
  minBrightness: 60,
  maxGlareRatio: 0.03,
  minSharpness: 60,
  maxMotion: 10,
}

export function toGray(rgba: Uint8ClampedArray): Float32Array {
  const gray = new Float32Array(rgba.length / 4)
  for (let i = 0; i < gray.length; i++) {
    gray[i] =
      0.299 * rgba[i * 4] + 0.587 * rgba[i * 4 + 1] + 0.114 * rgba[i * 4 + 2]
  }
  return gray
}

export function frameMetrics(
  gray: Float32Array,
  width: number,
  height: number,
  previous: Float32Array | null,
): FrameMetrics {
  let sum = 0
  let glare = 0
  let motion = 0
  for (let i = 0; i < gray.length; i++) {
    sum += gray[i]
    if (gray[i] > 245) glare++
    if (previous) motion += Math.abs(gray[i] - previous[i])
  }

  let lapSum = 0
  let lapSq = 0
  let n = 0
  for (let y = 1; y < height - 1; y++) {
    for (let x = 1; x < width - 1; x++) {
      const i = y * width + x
      const lap =
        4 * gray[i] -
        gray[i - 1] -
        gray[i + 1] -
        gray[i - width] -
        gray[i + width]
      lapSum += lap
      lapSq += lap * lap
      n++
    }
  }
  const lapMean = n ? lapSum / n : 0

  return {
    brightness: sum / gray.length,
    glareRatio: glare / gray.length,
    sharpness: n ? lapSq / n - lapMean * lapMean : 0,
    motion: previous ? motion / gray.length : 0,
  }
}

export type PixelHint = "too_dark" | "glare" | "hold_still" | "not_sharp"

// Fixed message templates (D-033): the hints never come from an LLM.
export const PIXEL_HINT_TEXT: Record<CaptureKind, Record<PixelHint, string>> = {
  card: {
    too_dark: "Too dark. Move to a brighter place.",
    glare: "Glare on the card. Tilt it slightly away from the light.",
    hold_still: "Hold still.",
    not_sharp: "Fit the card inside the frame and keep it in focus.",
  },
  selfie: {
    too_dark: "Too dark. Face a light or a window.",
    glare: "Too bright. Turn so the light is in front of you.",
    hold_still: "Hold still.",
    not_sharp: "Keep the phone steady.",
  },
}

/** Lighting comes first: nothing else can be judged in the dark. */
export function lightingHint(
  kind: CaptureKind,
  m: FrameMetrics,
): PixelHint | null {
  if (m.brightness < HINT_THRESHOLDS.minBrightness) return "too_dark"
  // The selfie skips glare: a bright wall inside the oval's box is not glare on the face.
  if (kind === "card" && m.glareRatio > HINT_THRESHOLDS.maxGlareRatio)
    return "glare"
  return null
}

/** Steadiness and focus come last, once the subject is framed. */
export function stabilityHint(m: FrameMetrics): PixelHint | null {
  if (m.motion > HINT_THRESHOLDS.maxMotion) return "hold_still"
  if (m.sharpness < HINT_THRESHOLDS.minSharpness) return "not_sharp"
  return null
}
