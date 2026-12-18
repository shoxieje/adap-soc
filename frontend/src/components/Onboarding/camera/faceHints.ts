// CAP-1 (D-033): selfie framing hints from MediaPipe face landmarks. GUIDANCE ONLY: never a
// check, never uploaded. The server runs face match (#5), liveness (#6) and the one-face check.
//
// Pose: the angle's size comes from the facial transformation matrix; its direction from the
// landmarks in the (unmirrored) video image, so "left" always means the applicant's own left.
// The thresholds are initial guesses to tune with the dev overlay; UX settings, not policy.

import { localizedRecord } from "@/lib/i18n"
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
export const FACE_HINT_TEXT: Record<FaceHint, string> = localizedRecord({
  no_face: [
    "No face detected. Look at the camera.",
    "Chưa thấy khuôn mặt. Hãy nhìn vào camera.",
  ],
  many_faces: [
    "Only your face should be in frame.",
    "Chỉ một mình bạn trong khung hình.",
  ],
  too_dark: [
    "Too dark. Face a lamp or window.",
    "Tối quá. Quay mặt về phía đèn hoặc cửa sổ.",
  ],
  backlit: [
    "Light is behind you. Turn toward the light.",
    "Đèn đang ở sau lưng. Quay mặt về phía đèn.",
  ],
  side_light: [
    "Uneven light. Turn toward the light.",
    "Ánh sáng lệch một bên. Quay về phía ánh sáng.",
  ],
  too_bright: [
    "Too bright. Avoid direct light.",
    "Sáng quá. Tránh ánh sáng chiếu thẳng.",
  ],
  too_far: ["Move closer.", "Lại gần hơn."],
  too_close: ["Move back a little.", "Lùi ra một chút."],
  centre: ["Center your face in the frame.", "Đưa khuôn mặt vào giữa khung."],
  look_straight: ["Look straight at the camera.", "Nhìn thẳng vào camera."],
  head_level: ["Keep your head level.", "Giữ đầu thẳng."],
  remove_glasses: ["Please remove your glasses.", "Vui lòng bỏ kính."],
  remove_mask: ["Please uncover your face.", "Vui lòng không che mặt."],
  open_eyes: ["Open your eyes.", "Mở mắt."],
  neutral: ["Close your mouth and relax.", "Ngậm miệng, thả lỏng khuôn mặt."],
  hold_still: ["Hold still.", "Giữ yên."],
})

export const FACE_THRESHOLDS = {
  minWidth: 0.55, // face width / oval width
  maxWidth: 1.0,
  maxOffset: 0.15, // face centre to oval centre, as a share of the oval size
  secondFace: 0.35, // a second face at least this share of the first's width counts
  // Degrees, before a baseline exists. A webcam off to one side of the screen reads 8–12° of
  // yaw on a person looking at the screen (Shox's clip, 2026-11-23).
  straightYaw: 15,
  // Before a baseline exists. A webcam sits above the screen, so a person reading the screen
  // looks down 15–20° from it: only a head clearly tipped away fails.
  straightPitch: 25,
  level: 10, // roll, degrees
  shadowPixel: 16,
  // Loosened on LFW faces dimmed to 45% (an evening room): 0.25 / 40 / 3 blocked 24% and a
  // 1.5 px blur blocked 20% of frontal faces; the server's liveness check decides (2026-11-23).
  darkShadows: 0.35,
  minSpread: 30, // face p95 − p5
  highlightPixel: 250,
  brightHighlights: 0.1,
  sideRatio: [0.45, 2.2] as [number, number], // a window to one side is normal indoors
  // Background p75 / face median, and the face median below which that matters. A bright wall
  // behind a well-lit face reads 2.2–2.5 at a face median of 85–98 (Shox's clip): not backlit.
  backlitRatio: 3.0,
  backlitFace: 70,
  minSharpness: 2.5, // normalised Tenengrad of the eye-to-mouth box at 64 px between the eyes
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
