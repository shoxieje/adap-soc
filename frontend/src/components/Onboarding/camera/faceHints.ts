// CAP-1 (D-033): live selfie hints from MediaPipe face landmarks. GUIDANCE ONLY: never a
// check, never sent anywhere. The server runs face match (#5), liveness (#6) and the
// one-face check on the captured image.
//
// TODO(Lead): these are v0 checks. Replace with:
// - Head pose from `facialTransformationMatrixes` (yaw, pitch and roll), not the nose-to-eyes
//   ratio; add pitch ("chin down") and roll ("keep your head level").
// - Eyes open and neutral expression from the face blendshapes (`eyeBlinkLeft/Right`,
//   `jawOpen`), with `outputFaceBlendshapes: true`.
// - Occlusion: glasses, mask or hat (blendshapes plus landmark visibility around the eyes
//   and mouth).
// - Light on the face: brightness of the face region from the landmarks, left vs right
//   side (side light), face vs background (backlight), not the whole oval's box.
// - Sharpness of the face region only.

import type { Rect } from "./frameQuality"

export interface Point {
  x: number // 0-1, share of the video width
  y: number // 0-1, share of the video height
}

export type FaceHint =
  | "no_face"
  | "many_faces"
  | "too_far"
  | "too_close"
  | "move_left"
  | "move_right"
  | "centre"
  | "look_straight"

// Fixed message templates. The preview is mirrored, so "left" and "right" are as the
// applicant sees themselves.
export const FACE_HINT_TEXT: Record<FaceHint, string> = {
  no_face: "We can't see your face. Look at the camera.",
  many_faces: "Only you should be in the frame.",
  too_far: "Move closer.",
  too_close: "Move back a little.",
  move_left: "Move a little to the left.",
  move_right: "Move a little to the right.",
  centre: "Centre your face in the oval.",
  look_straight: "Look straight at the camera.",
}

// Initial guesses, to tune with the dev overlay on real phones and webcams.
export const FACE_THRESHOLDS = {
  minWidth: 0.55, // face width / oval width
  maxWidth: 1.0,
  maxOffset: 0.15, // face centre to oval centre, as a share of the oval size
  maxYaw: 0.2, // nose offset from the eyes' midpoint, as a share of the eye distance
}

// MediaPipe face mesh indices.
const NOSE_TIP = 1
const EYE_OUTER_A = 33
const EYE_OUTER_B = 263

export interface FaceMeasure {
  width: number
  dx: number // on screen (mirrored): negative = left of the oval centre
  dy: number // negative = above the oval centre
  yaw: number
}

/** Where the face sits relative to the oval, in the units of FACE_THRESHOLDS. */
export function measureFace(
  face: Point[],
  oval: Rect,
  vw: number,
  vh: number,
): FaceMeasure {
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
  const a = face[EYE_OUTER_A]
  const b = face[EYE_OUTER_B]
  const eyeDistance = Math.abs(b.x - a.x) || 1e-6
  return {
    width: ((maxX - minX) * vw) / oval.w,
    // Mirrored preview: a face right of centre in the video shows left of centre.
    dx: -(cx - (oval.x + oval.w / 2)) / oval.w,
    dy: (cy - (oval.y + oval.h / 2)) / oval.h,
    yaw: (face[NOSE_TIP].x - (a.x + b.x) / 2) / eyeDistance,
  }
}

/** The most useful single hint, or null when the face is framed well. */
export function faceHint(
  faces: Point[][],
  oval: Rect,
  vw: number,
  vh: number,
): FaceHint | null {
  if (faces.length === 0) return "no_face"
  if (faces.length > 1) return "many_faces"
  const m = measureFace(faces[0], oval, vw, vh)
  if (m.width < FACE_THRESHOLDS.minWidth) return "too_far"
  if (m.width > FACE_THRESHOLDS.maxWidth) return "too_close"
  // Shown on the left → the applicant moves to their right (the mirror follows them).
  if (m.dx < -FACE_THRESHOLDS.maxOffset) return "move_right"
  if (m.dx > FACE_THRESHOLDS.maxOffset) return "move_left"
  if (Math.abs(m.dy) > FACE_THRESHOLDS.maxOffset) return "centre"
  if (Math.abs(m.yaw) > FACE_THRESHOLDS.maxYaw) return "look_straight"
  return null
}
