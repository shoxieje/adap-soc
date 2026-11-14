// CAP-1 (D-033): selfie framing hints from MediaPipe face landmarks. GUIDANCE ONLY: never a
// check, never uploaded. The server runs face match (#5), liveness (#6) and the one-face check.
//
// Pose: the angle's size comes from the facial transformation matrix; its direction from the
// landmarks in the (unmirrored) video image, so "left" always means the applicant's own left.
// The thresholds are initial guesses to tune with the dev overlay; UX settings, not policy.

import type { Point, Rect } from "./pixels"

export type FaceHint =
  | "no_face"
  | "many_faces"
  | "too_dark"
  | "backlit"
  | "side_light"
  | "too_bright"
  | "too_far"
  | "too_close"
  | "centre"
  | "look_straight"
  | "head_level"
  | "remove_glasses"
  | "remove_mask"
  | "open_eyes"
  | "neutral"
  | "hold_still"

// Fixed templates (D-033). The preview is mirrored; directions are the applicant's own.
export const FACE_HINT_TEXT: Record<FaceHint, string> = {
  no_face: "We can't see your face. Look at the camera.",
  many_faces: "Only you should be in the frame.",
  too_dark: "Too dark. Face a light or a window.",
  backlit: "The light is behind you. Turn to face it.",
  side_light: "The light is from one side. Turn towards it.",
  too_bright: "Too bright. Move out of direct light.",
  too_far: "Move closer.",
  too_close: "Move back a little.",
  centre: "Centre your face in the oval.",
  look_straight: "Look straight at the camera.",
  head_level: "Keep your head level.",
  remove_glasses: "Please take off your glasses.",
  remove_mask: "Please uncover your face.",
  open_eyes: "Keep your eyes open.",
  neutral: "Close your mouth and relax your face.",
  hold_still: "Hold still.",
}

export const FACE_THRESHOLDS = {
  minWidth: 0.55, // face width / oval width
  maxWidth: 1.0,
  maxOffset: 0.15, // face centre to oval centre, as a share of the oval size
  secondFace: 0.35, // a second face at least this share of the first's width counts
  straightYaw: 10, // degrees
  straightPitch: 15, // degrees from level, before a baseline exists
  level: 10, // roll, degrees
  shadowPixel: 16,
  darkShadows: 0.25,
  minSpread: 40, // face p95 − p5
  highlightPixel: 250,
  brightHighlights: 0.1,
  sideRatio: [0.6, 1.6] as [number, number],
  backlitRatio: 2.0, // background p75 / face median
  backlitFace: 90,
  minSharpness: 3, // normalised Tenengrad of the eye-to-mouth box at 64 px between the eyes
  blink: 0.5,
  jawOpen: 0.25,
  sunglasses: 0.45, // eye-region luma / cheek luma
  maskChroma: 18, // Cb/Cr distance, lower face vs cheeks
  softAfterMs: 3000, // glasses / mask hints stop blocking after this long
}

// MediaPipe face mesh indices.
export const LM = {
  noseTip: 1,
  rightEyeOuter: 33, // the applicant's right eye: the image's left in the unmirrored video
  leftEyeOuter: 263,
  forehead: 10,
  chin: 152,
  upperLip: 13,
  lowerLip: 14,
  rightCheek: 50,
  leftCheek: 280,
}

export interface Pose {
  yawLeft: number // degrees; + = turned to the applicant's own left
  pitch: number // degrees from the matrix; + = up (relative use only: phones are held low)
  roll: number // degrees, from the eye line
  noseHeight: number // gives pitch its direction: falls when the head tilts up
}

/** Euler angles from the 4×4 column-major facial transformation matrix (R = Ry·Rx·Rz). */
export function matrixAngles(data: number[]): {
  yaw: number
  pitch: number
  roll: number
} {
  const r = (i: number, j: number) => data[4 * j + i]
  const norm = (j: number) => Math.hypot(r(0, j), r(1, j), r(2, j)) || 1
  const n0 = norm(0)
  const n1 = norm(1)
  const n2 = norm(2)
  const deg = 180 / Math.PI
  return {
    yaw: Math.atan2(r(0, 2) / n2, r(2, 2) / n2) * deg,
    pitch: Math.asin(Math.max(-1, Math.min(1, -r(1, 2) / n2))) * deg,
    roll: Math.atan2(r(1, 0) / n0, r(1, 1) / n1) * deg,
  }
}

/** The nose's offset from the eyes' midpoint along the eye line, / eye distance. */
function noseOffset(face: Point[]): number {
  const a = face[LM.rightEyeOuter]
  const b = face[LM.leftEyeOuter]
  const n = face[LM.noseTip]
  return (n.x - (a.x + b.x) / 2) / (Math.abs(b.x - a.x) || 1e-6)
}

/**
 * Pitch's direction from the landmarks: the nose's height between the eyes and the mouth.
 * It falls (towards the eyes) when the head tilts up.
 */
export function noseHeight(face: Point[]): number {
  const a = face[LM.rightEyeOuter]
  const b = face[LM.leftEyeOuter]
  const eyes = (a.y + b.y) / 2
  const mouth = (face[LM.upperLip].y + face[LM.lowerLip].y) / 2
  return (face[LM.noseTip].y - eyes) / (mouth - eyes || 1e-6)
}

export function pose(
  face: Point[],
  matrix: number[] | null,
  vw: number,
  vh: number,
): Pose {
  const a = face[LM.rightEyeOuter]
  const b = face[LM.leftEyeOuter]
  const roll = (Math.atan2((b.y - a.y) * vh, (b.x - a.x) * vw) * 180) / Math.PI
  const offset = noseOffset(face)
  if (!matrix) {
    // No matrix: the v0 estimate (~60° per unit of offset), direction as below.
    return {
      yawLeft: offset * 60,
      pitch: 0,
      roll,
      noseHeight: noseHeight(face),
    }
  }
  const m = matrixAngles(matrix)
  // In the unmirrored image a head turned to the applicant's left moves the nose towards
  // the image's right: offset > 0.
  const sign = Math.abs(offset) > 0.02 ? Math.sign(offset) : Math.sign(m.yaw)
  return {
    yawLeft: Math.abs(m.yaw) * sign,
    pitch: m.pitch,
    roll,
    noseHeight: noseHeight(face),
  }
}

export interface Framing {
  width: number // face width / oval width
  dx: number // on screen (mirrored): negative = left of the oval centre
  dy: number // negative = above the oval centre
}

/** Where the face sits relative to the oval (in video pixels). */
export function framing(
  face: Point[],
  oval: Rect,
  vw: number,
  vh: number,
): Framing {
  let minX = 1
  let maxX = 0
  let minY = 1
  let maxY = 0
  for (const p of face) {
    minX = Math.min(minX, p.x)
    maxX = Math.max(maxX, p.x)
    minY = Math.min(minY, p.y)
    maxY = Math.max(maxY, p.y)
  }
  const cx = ((minX + maxX) / 2) * vw
  const cy = ((minY + maxY) / 2) * vh
  return {
    width: ((maxX - minX) * vw) / oval.w,
    // Mirrored preview: a face right of centre in the video shows left of centre.
    dx: -(cx - (oval.x + oval.w / 2)) / oval.w,
    dy: (cy - (oval.y + oval.h / 2)) / oval.h,
  }
}

export function faceWidth(face: Point[]): number {
  let minX = 1
  let maxX = 0
  for (const p of face) {
    minX = Math.min(minX, p.x)
    maxX = Math.max(maxX, p.x)
  }
  return maxX - minX
}

export interface FaceLight {
  shadows: number
  highlights: number
  spread: number // p95 − p5
  median: number
  sideRatio: number // mean(applicant's left half) / mean(right half)
  background: number // p75 of the background luma
}

export interface FaceSample {
  faces: number
  secondFace: boolean // a second face big enough to matter
  framing: Framing | null
  pose: Pose | null
  light: FaceLight | null
  sharpness: number | null
  blink: number | null // max of both eyes
  jawOpen: number | null
  sunglasses: boolean
  mask: boolean
}

/**
 * The highest-priority framing hint for the pre-roll and the still, or null when good.
 * `softSinceMs`: how long a glasses / mask hint has already been shown (it stops blocking).
 */
export function faceHint(
  s: FaceSample,
  opts: { pitchBaseline: number | null; still: boolean; softShownMs: number },
): FaceHint | null {
  const T = FACE_THRESHOLDS
  if (s.faces === 0) return "no_face"
  if (s.secondFace) return "many_faces"
  if (s.light) {
    const l = s.light
    if (l.shadows > T.darkShadows || l.spread < T.minSpread) return "too_dark"
    if (
      l.background / (l.median || 1) > T.backlitRatio &&
      l.median < T.backlitFace
    )
      return "backlit"
    if (
      s.pose &&
      Math.abs(s.pose.yawLeft) < T.straightYaw &&
      (l.sideRatio < T.sideRatio[0] || l.sideRatio > T.sideRatio[1])
    )
      return "side_light"
    if (l.highlights > T.brightHighlights) return "too_bright"
  }
  const f = s.framing
  if (f) {
    if (f.width < T.minWidth) return "too_far"
    if (f.width > T.maxWidth) return "too_close"
    if (Math.abs(f.dx) > T.maxOffset || Math.abs(f.dy) > T.maxOffset)
      return "centre"
  }
  if (s.pose) {
    const pitchOff =
      opts.pitchBaseline === null
        ? s.pose.pitch
        : s.pose.pitch - opts.pitchBaseline
    if (
      Math.abs(s.pose.yawLeft) > T.straightYaw ||
      Math.abs(pitchOff) > (opts.pitchBaseline === null ? T.straightPitch : 12)
    )
      return "look_straight"
    if (Math.abs(s.pose.roll) > T.level) return "head_level"
  }
  if (opts.softShownMs < T.softAfterMs) {
    if (s.sunglasses) return "remove_glasses"
    if (s.mask) return "remove_mask"
  }
  if (opts.still) {
    if (s.blink !== null && s.blink > T.blink) return "open_eyes"
    if (s.jawOpen !== null && s.jawOpen > T.jawOpen) return "neutral"
  }
  if (s.sharpness !== null && s.sharpness < T.minSharpness) return "hold_still"
  return null
}
