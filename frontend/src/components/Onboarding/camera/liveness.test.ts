/// <reference types="bun" />
import { describe, expect, test } from "bun:test"

import { HintDebouncer } from "./debounce"
import { type FaceSample, matrixAngles } from "./faceHints"
import {
  type ChallengeStep,
  cameraTooSmall,
  DEMO_FLASH,
  flashDuration,
  LIVENESS,
  LivenessRun,
} from "./liveness"
import { pickMimeType } from "./recorder"

function face(
  over: Partial<FaceSample["pose"]> = {},
  extra: Partial<FaceSample> = {},
): FaceSample {
  return {
    faces: 1,
    secondFace: false,
    framing: { width: 0.8, dx: 0, dy: 0 },
    pose: { yawLeft: 0, pitch: 5, roll: 0, noseHeight: 0.5, ...over },
    light: {
      shadows: 0,
      highlights: 0,
      spread: 120,
      median: 140,
      sideRatio: 1,
      background: 120,
    },
    sharpness: 10,
    blink: 0.1,
    jawOpen: 0.05,
    sunglasses: false,
    mask: false,
    ...extra,
  }
}

const CHALLENGE: ChallengeStep[] = [
  { action: "turn_left", gap_ms: 400 },
  { action: "look_up", gap_ms: 400 },
  { action: "straight", gap_ms: 0 },
]

/** Feed samples every 125 ms; returns the time after the last one. */
function feed(
  run: LivenessRun,
  start: number,
  n: number,
  s: FaceSample | null,
) {
  let t = start
  let last = run.sample(s, t)
  for (let i = 1; i < n; i++) {
    t += 125
    last = run.sample(s, t)
  }
  return { t, last }
}

function armed(run: LivenessRun) {
  let opened = false
  for (let i = 0; i < LIVENESS.armSamples; i++) {
    const r = run.sample(face(), i * 125)
    if (r.commands.includes("open_session")) opened = true
  }
  expect(opened).toBe(true)
}

describe("LivenessRun", () => {
  test("pre-roll asks for framing until the face is good, then opens the session", () => {
    const run = new LivenessRun(false)
    expect(run.sample(face({}, { faces: 0 }), 0).view.hint).toBe("no_face")
    expect(run.sample(face({ yawLeft: 25 }), 125).view.hint).toBe(
      "look_straight",
    )
    armed(run)
  })

  test("one bad sample in the pre-roll does not restart the count; two do", () => {
    const opensAt = (blips: number) => {
      const run = new LivenessRun(false)
      let t = 0
      const step = (s: FaceSample) => {
        t += 125
        return run.sample(s, t).commands.includes("open_session")
      }
      for (let i = 0; i < LIVENESS.armSamples - 1; i++) step(face())
      for (let i = 0; i < blips; i++) step(face({ yawLeft: 25 }))
      return step(face())
    }
    expect(opensAt(1)).toBe(true)
    expect(opensAt(2)).toBe(false)
  })

  test("looking down at a laptop screen (pitch 20°) is good enough to start", () => {
    const run = new LivenessRun(false)
    expect(run.sample(face({ pitch: 20 }), 0).view.hint).toBeNull()
  })

  test("walks the challenge and ends with the still and the flash", () => {
    const run = new LivenessRun(false)
    armed(run)
    run.begin(CHALLENGE, 15000, 1000, 0)
    let t = 1000
    // Lead-in, then the left turn held long enough.
    ;({ t } = feed(run, t, 4, face()))
    let r = feed(run, t + 125, 8, face({ yawLeft: 30 }))
    expect(r.last.view.step).toBe(1) // moved on to look_up
    // Gap, then look up (pitch +15 and the nose higher).
    r = feed(run, r.t + 600, 8, face({ pitch: 20, noseHeight: 0.4 }))
    expect(r.last.view.step).toBe(2)
    // Straight: still + flash.
    const commands: string[] = []
    let tt = r.t + 600
    for (let i = 0; i < 12; i++) {
      tt += 125
      commands.push(...run.sample(face(), tt).commands)
    }
    expect(commands).toEqual(["grab_still", "flash"])
  })

  test("turns and the final straight look are measured from the resting yaw", () => {
    // A webcam off to one side: looking at the screen reads −10° of yaw.
    const rest = { yawLeft: -10 }
    const run = new LivenessRun(false)
    let t = 0
    for (let i = 0; i < LIVENESS.armSamples; i++) {
      t += 125
      run.sample(face(rest), t)
    }
    run.begin(CHALLENGE, 15000, t, 0)
    ;({ t } = feed(run, t, 4, face(rest)))
    // 25° from rest is a turn; −10 + 25 = 15 in absolute terms.
    let r = feed(run, t + 125, 8, face({ yawLeft: 15 }))
    expect(r.last.view.step).toBe(1)
    r = feed(run, r.t + 600, 8, face({ ...rest, pitch: 20, noseHeight: 0.4 }))
    expect(r.last.view.step).toBe(2)
    const commands: string[] = []
    let tt = r.t + 600
    for (let i = 0; i < 12; i++) {
      tt += 125
      commands.push(...run.sample(face(rest), tt).commands)
    }
    expect(commands).toEqual(["grab_still", "flash"])
  })

  test("a turn the wrong way discards the recording", () => {
    const run = new LivenessRun(false)
    armed(run)
    run.begin(CHALLENGE, 15000, 0, 0)
    const r = run.sample(face({ yawLeft: -30 }), 500)
    expect(r.discard).toBe("wrong_direction")
    expect(r.view.phase).toBe("preroll")
  })

  test("the cap discards early enough that the tail still fits under it", () => {
    const run = new LivenessRun(false)
    armed(run)
    run.begin(CHALLENGE, 15000, 0, 0)
    const lastStop = 15000 - LIVENESS.capMarginMs - LIVENESS.tailMs
    expect(run.sample(face(), lastStop - 1).discard).toBeNull()
    expect(run.sample(face(), lastStop + 1).discard).toBe("cap")
  })

  test("the flash still to come is kept under the cap", () => {
    const run = new LivenessRun(false)
    armed(run)
    run.begin(CHALLENGE, 15000, 0, 3700)
    const lastStop = 15000 - LIVENESS.capMarginMs - LIVENESS.tailMs - 3700
    expect(run.sample(face(), lastStop - 1).discard).toBeNull()
    expect(run.sample(face(), lastStop + 1).discard).toBe("cap")
  })

  test("timed mode: the longest challenge and the flash fit under the cap", () => {
    // The server's longest draw: three actions, each followed by the longest gap (1.5 s).
    const longest: ChallengeStep[] = [
      { action: "turn_left", gap_ms: 1500 },
      { action: "look_up", gap_ms: 1500 },
      { action: "turn_right", gap_ms: 1500 },
      { action: "straight", gap_ms: 0 },
    ]
    const run = new LivenessRun(true)
    run.sample(null, 0)
    run.sample(null, LIVENESS.countdownMs + 1)
    run.begin(longest, 15000, 10_000, flashDuration(DEMO_FLASH))
    const commands: string[] = []
    for (let t = 10_000; t < 30_000; t += 125) {
      const r = run.sample(null, t)
      expect(r.discard).toBeNull()
      commands.push(...r.commands)
    }
    expect(commands).toEqual(["grab_still", "flash"])
  })

  test("a failed session open waits before opening again, and the wait grows", () => {
    const run = new LivenessRun(false)
    armed(run)
    run.sessionFailed(1000)
    const opens = (from: number, to: number) => {
      const at: number[] = []
      for (let t = from; t < to; t += 125)
        if (run.sample(face(), t).commands.includes("open_session")) at.push(t)
      return at
    }
    const first = opens(1000, 1000 + LIVENESS.retryMs + 2000)
    expect(first.length).toBe(1)
    expect(first[0]).toBeGreaterThanOrEqual(1000 + LIVENESS.retryMs)
    run.sessionFailed(first[0])
    const second = opens(first[0], first[0] + 2 * LIVENESS.retryMs + 2000)
    expect(second.length).toBe(1)
    expect(second[0] - first[0]).toBeGreaterThanOrEqual(2 * LIVENESS.retryMs)
  })

  test("timed mode: a failed session open restarts the countdown after the wait", () => {
    const run = new LivenessRun(true)
    run.sample(null, 0)
    expect(run.sample(null, LIVENESS.countdownMs + 1).commands).toEqual([
      "open_session",
    ])
    run.sessionFailed(LIVENESS.countdownMs + 100)
    let reopened: number | null = null
    for (let t = LIVENESS.countdownMs + 225; t < 20_000; t += 125)
      if (run.sample(null, t).commands.includes("open_session")) {
        reopened = t
        break
      }
    expect(reopened).not.toBeNull()
    expect(reopened! - (LIVENESS.countdownMs + 100)).toBeGreaterThanOrEqual(
      LIVENESS.retryMs + LIVENESS.countdownMs,
    )
  })

  test("a camera under the server's minimum is refused before any session", () => {
    expect(cameraTooSmall(640, 360)).toBe(true)
    expect(cameraTooSmall(360, 640)).toBe(true)
    expect(cameraTooSmall(640, 480)).toBe(false)
    expect(cameraTooSmall(1280, 720)).toBe(false)
  })

  test("a second face discards; two discards show the tips", () => {
    const run = new LivenessRun(false)
    for (let k = 0; k < 2; k++) {
      armed(run)
      run.begin(CHALLENGE, 15000, 0, 0)
      expect(run.sample(face({}, { secondFace: true }), 400).discard).toBe(
        "many_faces",
      )
    }
    expect(run.sample(face(), 0).view.phase).toBe("tips")
    run.dismissTips()
    expect(run.sample(face(), 0).view.phase).toBe("preroll")
  })

  test("timed mode: countdown, fixed step times, still in the straight step", () => {
    const run = new LivenessRun(true)
    expect(run.sample(null, 0).commands).toEqual([])
    expect(run.sample(null, LIVENESS.countdownMs + 1).commands).toEqual([
      "open_session",
    ])
    run.begin(CHALLENGE, 15000, 10_000, 0)
    const commands: string[] = []
    for (let t = 10_000; t < 20_000; t += 125)
      commands.push(...run.sample(null, t).commands)
    expect(commands).toEqual(["grab_still", "flash"])
  })
})

describe("HintDebouncer", () => {
  test("needs two samples and holds a hint for 600 ms", () => {
    const d = new HintDebouncer<string>()
    expect(d.next("dark", 0)).toBeNull()
    expect(d.next("dark", 125)).toBe("dark")
    expect(d.next(null, 250)).toBe("dark")
    expect(d.next(null, 375)).toBe("dark") // held: shown 250 ms ago
    expect(d.next(null, 800)).toBeNull()
  })
})

describe("pose", () => {
  test("matrix angles round-trip a known rotation", () => {
    const yaw = (20 * Math.PI) / 180
    // Ry(20°) as a column-major 4×4.
    const data = [
      Math.cos(yaw),
      0,
      -Math.sin(yaw),
      0,
      0,
      1,
      0,
      0,
      Math.sin(yaw),
      0,
      Math.cos(yaw),
      0,
      0,
      0,
      0,
      1,
    ]
    const a = matrixAngles(data)
    expect(a.yaw).toBeCloseTo(20, 5)
    expect(a.pitch).toBeCloseTo(0, 5)
    expect(a.roll).toBeCloseTo(0, 5)
  })
})

describe("pickMimeType", () => {
  test("Chrome gets VP8 WebM, Safari H.264 MP4", () => {
    const chrome = new Set([
      "video/webm;codecs=vp8",
      "video/webm;codecs=vp9",
      "video/mp4",
    ])
    const safari = new Set(["video/mp4;codecs=avc1.42E01E", "video/mp4"])
    expect(pickMimeType((t) => chrome.has(t))).toBe("video/webm;codecs=vp8")
    expect(pickMimeType((t) => safari.has(t))).toBe(
      "video/mp4;codecs=avc1.42E01E",
    )
    expect(pickMimeType(() => false)).toBe("")
  })
})
