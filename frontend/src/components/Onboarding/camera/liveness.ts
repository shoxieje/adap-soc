// The liveness challenge as the browser runs it (D-035). The SERVER draws the challenge and
// its nonce, and decides; the browser records the challenge as one clip and only GUIDES:
// detecting that a step is done advances the instruction and is never uploaded.
// After the final "straight" step and the still, the component runs the colour flash
// (D-045) while the recorder keeps recording, then stops.
//
// Pure: the component feeds samples and the times, this returns what to show and do.

import { localizedRecord, tx } from "@/lib/i18n"
import {
  FACE_THRESHOLDS,
  type FaceHint,
  type FaceSample,
  faceHint,
} from "./faceHints"

export interface ChallengeStep {
  action: string // turn_left, turn_right, look_up, near, straight (the pool is M1's call)
  gap_ms: number
}

export type DiscardReason =
  | "cap"
  | "face_lost"
  | "many_faces"
  | "wrong_direction"
  | "camera"
  | "hidden"
  | "recorder"

export type Command = "open_session" | "grab_still" | "flash"

/** The flash step the server drew (D-045). */
export interface FlashPlan {
  colours: string[]
  segment_ms: number
  fade_ms: number
  lead_ms: number
}

/** The flash colours as painted: the same sRGB as `FLASH_RGB` in ekyc/contracts/liveness.py. */
export const FLASH_CSS: Record<string, string> = {
  blue: "rgb(0, 0, 255)",
  red: "rgb(255, 0, 0)",
  green: "rgb(0, 255, 0)",
  white: "rgb(255, 255, 255)",
}

/** The flash the demo samples play (no session is opened for them): the same timing as
 * `liveness_clip.flash` in thresholds.yaml. The samples' frames were made without it, so #6
 * has no flash to score on a sample (`flash_score: null`). */
export const DEMO_FLASH: FlashPlan = {
  colours: ["blue", "red", "white", "green", "red"],
  segment_ms: 500,
  fade_ms: 150,
  lead_ms: 500,
}

/** How long the flash step keeps the recording going, the lead-in included. */
export function flashDuration(plan: FlashPlan): number {
  return plan.lead_ms + plan.colours.length * plan.segment_ms
}

export interface View {
  phase: "preroll" | "armed" | "recording" | "finishing" | "tips"
  step: number | null // index into the challenge while recording
  text: string
  hint: FaceHint | null
  arrow: "left" | "right" | "up" | null
}

export const ACTION_TEXT: Record<string, string> = localizedRecord({
  turn_left: ["Slowly turn your head left.", "Từ từ quay đầu sang trái."],
  turn_right: ["Slowly turn your head right.", "Từ từ quay đầu sang phải."],
  look_up: ["Slowly look up.", "Từ từ ngước lên."],
  near: ["Move the phone closer.", "Đưa điện thoại lại gần."],
  straight: [
    "Look straight ahead and hold still.",
    "Nhìn thẳng vào camera và giữ yên.",
  ],
})

export const LIVENESS = {
  armSamples: 6, // good framing samples before the session opens (~0.75 s)
  armBadRun: 2, // bad samples in a row that restart that count (one blip does not)
  leadInMs: 300,
  minShownMs: 700, // a step is shown at least this long
  straightShownMs: 800,
  repeatAfterMs: 4000,
  capMarginMs: 500, // an honest client never uploads an over-cap clip, tail included
  retryMs: 2000, // after a failed session open; doubles each time, up to maxRetryMs
  maxRetryMs: 30_000,
  minShortSide: 480, // liveness_clip.min_short_side in thresholds.yaml
  faceLostMs: 1000,
  turnDeg: 20,
  lookUpDeg: 12,
  nearRatio: 1.3,
  straightYaw: 8,
  straightPitch: 10,
  straightRoll: 10,
  holdSamples: { turn: 2, look_up: 2, near: 3, straight: 4 },
  tailMs: 600, // the camera's delay: the last colour's reflection must reach the clip
  tipsAfterDiscards: 2,
  // Timed mode (no face model): each action is shown for a fixed time.
  timedActionMs: 1400, // three actions, three gaps of up to 1.5 s and the flash fit the cap
  timedStraightMs: 1500,
  timedStillAtMs: 1000,
  countdownMs: 3000,
}

interface Baseline {
  yaw: number // the resting yaw: a webcam off to one side reads 8–12° on a straight look
  pitch: number
  noseHeight: number
  width: number
  blink: number
}

/** The server would reject this camera's clip and still on every attempt (CLIP_RESOLUTION). */
export function cameraTooSmall(width: number, height: number): boolean {
  return Math.min(width, height) < LIVENESS.minShortSide
}

function median(values: number[]): number {
  const s = [...values].sort((a, b) => a - b)
  return s[Math.floor(s.length / 2)] ?? 0
}

export class LivenessRun {
  private phase: View["phase"] = "preroll"
  private good: FaceSample[] = []
  private badRun = 0
  private baseline: Baseline | null = null
  private challenge: ChallengeStep[] = []
  private capMs = 0
  private flashMs = 0
  private t0 = 0
  private index = 0
  private shownAt = 0
  private gapUntil = 0
  private held = 0
  private lostSince: number | null = null
  private discards = 0
  private softSince: number | null = null
  private prerollStarted: number | null = null
  private failedOpens = 0
  private retryAt = 0

  constructor(readonly timed: boolean) {}

  get discardCount(): number {
    return this.discards
  }

  /** The server's challenge arrived and the recorder fired its `start` event at `t0`.
   * `flashMs` is the flash step that still has to fit under the cap after the challenge. */
  begin(
    challenge: ChallengeStep[],
    capMs: number,
    t0: number,
    flashMs: number,
  ): void {
    this.challenge = challenge
    this.capMs = capMs
    this.flashMs = flashMs
    this.t0 = t0
    this.index = 0
    this.shownAt = t0 + LIVENESS.leadInMs
    this.gapUntil = 0
    this.held = 0
    this.lostSince = null
    this.failedOpens = 0
    this.phase = "recording"
  }

  /** Something outside the samples broke the recording; start again from the pre-roll. */
  discard(_reason: DiscardReason): void {
    this.discards++
    this.good = []
    this.baseline = null
    this.prerollStarted = null
    this.phase =
      this.discards >= LIVENESS.tipsAfterDiscards &&
      this.discards % LIVENESS.tipsAfterDiscards === 0
        ? "tips"
        : "preroll"
  }

  /** The applicant read the tips screen. */
  dismissTips(): void {
    if (this.phase === "tips") this.phase = "preroll"
  }

  /** The session could not be opened (network, server): back to the pre-roll after a wait
   * that doubles with each failure in a row, no discard. */
  sessionFailed(now: number): void {
    this.phase = "preroll"
    this.good = []
    this.prerollStarted = null
    this.retryAt =
      now +
      Math.min(LIVENESS.retryMs * 2 ** this.failedOpens, LIVENESS.maxRetryMs)
    this.failedOpens++
  }

  /**
   * One sample. `s` is null in timed mode (no face model). Returns the view and the commands
   * to run now; a discard reason when the recording must be thrown away.
   */
  sample(
    s: FaceSample | null,
    now: number,
  ): { view: View; commands: Command[]; discard: DiscardReason | null } {
    if (this.phase === "tips")
      return this.out({
        phase: "tips",
        step: null,
        text: "",
        hint: null,
        arrow: null,
      })
    if (this.phase === "finishing")
      return this.out({
        phase: "finishing",
        step: null,
        text: tx("Checking…", "Đang kiểm tra…"),
        hint: null,
        arrow: null,
      })
    if (this.phase === "preroll" || this.phase === "armed")
      return this.preroll(s, now)
    return this.recording(s, now)
  }

  private out(
    view: View,
    commands: Command[] = [],
    discard: DiscardReason | null = null,
  ) {
    return { view, commands, discard }
  }

  private preroll(s: FaceSample | null, now: number) {
    if (this.phase === "armed")
      return this.out({
        phase: "armed",
        step: null,
        text: tx("Get ready…", "Chuẩn bị…"),
        hint: null,
        arrow: null,
      })
    if (now < this.retryAt)
      return this.out({
        phase: "preroll",
        step: null,
        text: tx("Get ready…", "Chuẩn bị…"),
        hint: null,
        arrow: null,
      })

    if (this.timed) {
      this.prerollStarted ??= now
      const left = LIVENESS.countdownMs - (now - this.prerollStarted)
      if (left > 0) {
        const secs = Math.ceil(left / 1000)
        const text = tx(
          `Center your face in the oval. Starting in ${secs}…`,
          `Đưa khuôn mặt vào khung và nhìn camera. Bắt đầu sau ${secs}…`,
        )
        return this.out({
          phase: "preroll",
          step: null,
          text,
          hint: null,
          arrow: null,
        })
      }
      this.phase = "armed"
      return this.out(
        {
          phase: "armed",
          step: null,
          text: tx("Get ready…", "Chuẩn bị…"),
          hint: null,
          arrow: null,
        },
        ["open_session"],
      )
    }

    const hint = s
      ? faceHint(s, {
          pitchBaseline: null,
          still: false,
          softShownMs: this.softShown(s, now),
        })
      : "no_face"
    if (hint !== null || !s) {
      this.badRun++
      if (this.badRun >= LIVENESS.armBadRun || !s || s.faces === 0)
        this.good = []
      return this.out({
        phase: "preroll",
        step: null,
        text: tx("Get ready…", "Chuẩn bị…"),
        hint,
        arrow: null,
      })
    }
    this.badRun = 0
    this.good.push(s)
    if (this.good.length < LIVENESS.armSamples)
      return this.out({
        phase: "preroll",
        step: null,
        text: tx("Get ready…", "Chuẩn bị…"),
        hint: null,
        arrow: null,
      })

    this.baseline = {
      yaw: median(this.good.map((g) => g.pose?.yawLeft ?? 0)),
      pitch: median(this.good.map((g) => g.pose?.pitch ?? 0)),
      noseHeight: median(this.good.map((g) => g.pose?.noseHeight ?? 0)),
      width: median(this.good.map((g) => g.framing?.width ?? 0)),
      blink: median(this.good.map((g) => g.blink ?? 0)),
    }
    this.phase = "armed"
    return this.out(
      {
        phase: "armed",
        step: null,
        text: tx("Get ready…", "Chuẩn bị…"),
        hint: null,
        arrow: null,
      },
      ["open_session"],
    )
  }

  private softShown(s: FaceSample, now: number): number {
    if (!s.sunglasses && !s.mask) {
      this.softSince = null
      return 0
    }
    this.softSince ??= now
    return now - this.softSince
  }

  private recording(s: FaceSample | null, now: number) {
    if (
      now - this.t0 >
      this.capMs - LIVENESS.capMarginMs - LIVENESS.tailMs - this.flashMs
    )
      return this.fail("cap")
    if (s) {
      if (s.faces === 0) {
        this.lostSince ??= now
        if (now - this.lostSince > LIVENESS.faceLostMs)
          return this.fail("face_lost")
      } else this.lostSince = null
      if (s.secondFace) return this.fail("many_faces")
    }

    const step = this.challenge[this.index]
    const arrow = arrowFor(step.action)
    const base = {
      phase: "recording" as const,
      step: this.index,
      hint: null,
      arrow,
    }
    if (now < this.shownAt)
      return this.out({
        ...base,
        text: tx("Get ready…", "Chuẩn bị…"),
        arrow: null,
      })
    if (now < this.gapUntil)
      return this.out({ ...base, text: "…", arrow: null })

    const shownFor = now - this.shownAt
    const actionText = ACTION_TEXT[step.action] ?? step.action
    const text =
      shownFor > LIVENESS.repeatAfterMs
        ? tx(`Keep going. ${actionText}`, `Tiếp tục nhé. ${actionText}`)
        : actionText

    // Timed mode: the step ends by the clock.
    if (this.timed) {
      const isStraight = step.action === "straight"
      const duration = isStraight
        ? LIVENESS.timedStraightMs
        : LIVENESS.timedActionMs
      if (
        isStraight &&
        shownFor >= LIVENESS.timedStillAtMs &&
        this.held === 0
      ) {
        this.held = 1
        return this.out({ ...base, text }, ["grab_still"])
      }
      if (shownFor < duration) return this.out({ ...base, text })
      return this.advance(now, base, text)
    }

    if (!s || s.faces === 0 || !s.pose || !s.framing) {
      this.held = 0
      return this.out({ ...base, text })
    }
    const p = s.pose
    const b = this.baseline!
    const L = LIVENESS
    let done = false
    let need = L.holdSamples.turn
    switch (step.action) {
      case "turn_left":
      case "turn_right": {
        const wanted = step.action === "turn_left" ? 1 : -1
        const yaw = p.yawLeft - b.yaw
        if (yaw * -wanted >= L.turnDeg) return this.fail("wrong_direction")
        done = yaw * wanted >= L.turnDeg
        break
      }
      case "look_up":
        need = L.holdSamples.look_up
        // Size from the matrix, direction from the landmarks (the nose rises towards the eyes).
        done =
          Math.abs(p.pitch - b.pitch) >= L.lookUpDeg &&
          p.noseHeight < b.noseHeight
        break
      case "near":
        need = L.holdSamples.near
        done = s.framing.width >= b.width * L.nearRatio
        break
      case "straight": {
        need = L.holdSamples.straight
        const eyesOpen =
          (s.blink ?? 0) <= Math.max(FACE_THRESHOLDS.blink, b.blink + 0.3)
        const sharp =
          s.sharpness === null || s.sharpness >= FACE_THRESHOLDS.minSharpness
        done =
          Math.abs(p.yawLeft - b.yaw) <= L.straightYaw &&
          Math.abs(p.pitch - b.pitch) <= L.straightPitch &&
          Math.abs(p.roll) <= L.straightRoll &&
          eyesOpen &&
          sharp
        if (!eyesOpen) return this.out({ ...base, text, hint: "open_eyes" })
        break
      }
    }
    this.held = done ? this.held + 1 : 0
    const minShown =
      step.action === "straight" ? L.straightShownMs : L.minShownMs
    if (this.held < need || shownFor < minShown)
      return this.out({ ...base, text })
    if (step.action === "straight") {
      this.phase = "finishing"
      return this.out(
        {
          phase: "finishing",
          step: this.index,
          text: tx("Checking…", "Đang kiểm tra…"),
          hint: null,
          arrow: null,
        },
        ["grab_still", "flash"],
      )
    }
    return this.advance(now, base, text)
  }

  private advance(now: number, base: Omit<View, "text">, text: string) {
    const step = this.challenge[this.index]
    if (this.index === this.challenge.length - 1) {
      this.phase = "finishing"
      return this.out(
        {
          ...base,
          phase: "finishing",
          text: tx("Checking…", "Đang kiểm tra…"),
          arrow: null,
        },
        ["flash"],
      )
    }
    this.index++
    this.held = 0
    this.gapUntil = now + step.gap_ms
    this.shownAt = this.gapUntil
    return this.out({ ...base, text, arrow: null })
  }

  private fail(reason: DiscardReason) {
    this.discard(reason)
    return this.out(
      {
        phase: this.phase,
        step: null,
        text: tx("Let's start over.", "Làm lại từ đầu nhé."),
        hint: null,
        arrow: null,
      },
      [],
      reason,
    )
  }
}

function arrowFor(action: string): View["arrow"] {
  if (action === "turn_left") return "left"
  if (action === "turn_right") return "right"
  if (action === "look_up") return "up"
  return null
}
