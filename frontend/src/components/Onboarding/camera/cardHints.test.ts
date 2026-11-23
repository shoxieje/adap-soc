/// <reference types="bun" />
import { describe, expect, test } from "bun:test"

import { ID1_ASPECT, type Quad } from "./cardDetect"
import { CardTracker, cardHint } from "./cardHints"
import type { CardQuality } from "./cardQuality"
import { TimedHintDebouncer } from "./debounce"

// The rectangle on screen, mapped to video pixels; a 1920 × 1080 frame.
const FRAME = { w: 1920, h: 1080 }
const GUIDE = { x: 560, y: 287, w: 800, h: 800 / ID1_ASPECT }
const GOOD: CardQuality = {
  sharpness: 0.8,
  exposure: { shadows: 0, highlights: 0, median: 180, spread: 150 },
  glare: false,
  glareBlobs: 0,
  textTiles: 6,
}

/** A level card of `width` px centred at (cx, cy), seen three times (so it is "present"). */
function hintFor(cx: number, cy: number, width: number) {
  const h = width / ID1_ASPECT
  const quad: Quad = {
    corners: [
      { x: cx - width / 2, y: cy - h / 2 },
      { x: cx + width / 2, y: cy - h / 2 },
      { x: cx + width / 2, y: cy + h / 2 },
      { x: cx - width / 2, y: cy + h / 2 },
    ],
    support: [1, 1, 1, 1],
    score: 0.9,
    portrait: false,
    textured: 0.4,
  }
  const tracker = new CardTracker()
  let track = tracker.push(quad, 1, FRAME, GUIDE)
  track = tracker.push(quad, 1, FRAME, GUIDE)
  track = tracker.push(quad, 1, FRAME, GUIDE)
  return cardHint(track, GOOD, false, false)
}

const CX = GUIDE.x + GUIDE.w / 2
const CY = GUIDE.y + GUIDE.h / 2

describe("the card must fit inside the rectangle", () => {
  test("inside and filling it: capture", () => {
    expect(hintFor(CX, CY, 780)).toBeNull()
  })
  test("sticking out of one side: move it into the frame", () => {
    expect(hintFor(CX + 200, CY, 780)).toBe("move_into_frame")
    expect(hintFor(CX, CY - 160, 780)).toBe("move_into_frame")
  })
  test("too small for the rectangle: move closer", () => {
    expect(hintFor(CX, CY, 440)).toBe("move_closer")
  })
  test("bigger than the rectangle: move back", () => {
    expect(hintFor(CX, CY, 1040)).toBe("move_back")
  })
})

describe("the card pill stays calm", () => {
  test("a hint shows only after holding 700 ms, and a blip is ignored", () => {
    const d = new TimedHintDebouncer<string>("no_card", "no_card")
    expect(d.next("hold_still", 0)).toBe("no_card")
    expect(d.next("hold_still", 300)).toBe("no_card")
    expect(d.next("glare", 400)).toBe("no_card") // a one-sample blip resets the clock
    expect(d.next("hold_still", 500)).toBe("no_card")
    expect(d.next("hold_still", 1300)).toBe("hold_still")
  })
  test("all good shows within 300 ms", () => {
    const d = new TimedHintDebouncer<string>("no_card", "no_card")
    d.next(null, 0)
    expect(d.next(null, 350)).toBeNull()
  })
})
