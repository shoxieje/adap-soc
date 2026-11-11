// The selfie as an active liveness sequence (D-035): far → closer → two head turns in a
// random order → look straight. The browser only GUIDES and captures a frame per step;
// liveness (#6) verifies the frames and the asked order on the server.
//
// TODO(Lead): these are v0 checks. Replace with:
// - Real distance change: between "far" and "near", the face geometry must change with
//   perspective (nose-to-ear vs eye-to-eye ratios), not only scale. A photo moved closer
//   scales evenly; a real face does not.
// - Turn trajectory: yaw must change smoothly from centre to the turn and back, with a
//   plausible speed. Jumps between samples suggest a spliced or replayed video.
// - Same face throughout: landmark geometry stays consistent across steps (a cheap proxy;
//   the server compares face embeddings).
// - Pacing: minimum hold times and randomised timing, so a recording cannot follow a fixed
//   rhythm. Today a step can pass in about a quarter of a second.
// - Challenge from the server (D-035), with a session nonce bound to the uploaded frames.
// - Virtual-camera signs (device label, frame-timing regularity): a weak signal only, see F18.

import {
  FACE_HINT_TEXT,
  type FaceHint,
  faceHint,
  measureFace,
  type Point,
} from "./faceHints"
import type { Rect } from "./frameQuality"

export type LivenessStep =
  | "far"
  | "near"
  | "turn_left"
  | "turn_right"
  | "straight"

// PLACEHOLDER: the server picks the challenge order per session (D-035). Until the
// onboarding API exists, the browser draws it.
export function challengeOrder(): LivenessStep[] {
  const turns: LivenessStep[] =
    Math.random() < 0.5
      ? ["turn_left", "turn_right"]
      : ["turn_right", "turn_left"]
  return ["far", "near", ...turns, "straight"]
}

/** Oval height as a share of the viewport, per step: small at arm's length, large up close. */
export const OVAL_SHARE: Record<LivenessStep, number> = {
  far: 0.36,
  near: 0.6,
  turn_left: 0.6,
  turn_right: 0.6,
  straight: 0.6,
}

/** Samples (~125 ms each) the step must hold before its frame is taken. */
export const HOLD_SAMPLES: Record<LivenessStep, number> = {
  far: 4,
  near: 4,
  turn_left: 2,
  turn_right: 2,
  straight: 10, // the sharpest of these becomes the selfie for face match
}

export const STEP_TEXT: Record<LivenessStep, string> = {
  far: "Hold the phone at arm's length and fit your face in the oval.",
  near: "Now bring the phone closer, so your face fills the oval.",
  turn_left: "Slowly turn your head to the left.",
  turn_right: "Slowly turn your head to the right.",
  straight: "Look straight at the camera and hold still.",
}

// Initial guesses, to tune with the dev overlay on real phones.
export const SEQUENCE_THRESHOLDS = {
  minTurn: 0.35, // |yaw| that counts as a head turn (FACE_THRESHOLDS.maxYaw is "straight")
  minCloser: 1.3, // face width at "near" / face width at "far", in video pixels
  turnMinWidth: 0.45, // looser framing while turning
  turnMaxWidth: 1.15,
  turnMaxOffset: 0.25,
}

export type SequenceHint = FaceHint | "move_closer_than_before"

export const SEQUENCE_HINT_TEXT: Record<SequenceHint, string> = {
  ...FACE_HINT_TEXT,
  move_closer_than_before: "Closer still. Bring the phone nearer to your face.",
}

export interface StepCheck {
  ok: boolean
  hint: SequenceHint | null // null with ok=false: keep following the step's instruction
  faceWidthPx: number | null
  yaw: number | null
}

/**
 * Whether this frame satisfies the current step. `farWidthPx` is the face width measured
 * when "far" was taken; "near" must be clearly larger, as a real face is when it comes
 * closer. In the video image a head turned to the applicant's left moves the nose towards
 * the image's right, so the yaw is positive.
 */
export function checkStep(
  step: LivenessStep,
  faces: Point[][],
  oval: Rect,
  vw: number,
  vh: number,
  farWidthPx: number | null,
): StepCheck {
  if (faces.length !== 1) {
    const hint = faceHint(faces, oval, vw, vh)
    return { ok: false, hint, faceWidthPx: null, yaw: null }
  }
  const m = measureFace(faces[0], oval, vw, vh)
  const faceWidthPx = m.width * oval.w
  const base = { faceWidthPx, yaw: m.yaw }

  if (step === "turn_left" || step === "turn_right") {
    const t = SEQUENCE_THRESHOLDS
    if (m.width < t.turnMinWidth) return { ok: false, hint: "too_far", ...base }
    if (m.width > t.turnMaxWidth)
      return { ok: false, hint: "too_close", ...base }
    if (Math.abs(m.dx) > t.turnMaxOffset || Math.abs(m.dy) > t.turnMaxOffset)
      return { ok: false, hint: "centre", ...base }
    const wanted = step === "turn_left" ? 1 : -1
    return { ok: m.yaw * wanted > t.minTurn, hint: null, ...base }
  }

  const framing = faceHint(faces, oval, vw, vh)
  if (framing) return { ok: false, hint: framing, ...base }
  if (
    step === "near" &&
    farWidthPx !== null &&
    faceWidthPx < farWidthPx * SEQUENCE_THRESHOLDS.minCloser
  )
    return { ok: false, hint: "move_closer_than_before", ...base }
  return { ok: true, hint: null, ...base }
}
