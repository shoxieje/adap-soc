// The guide shapes drawn over the live video, and their mapping to video pixels.

import type { Rect } from "./pixels"

const ID1_RATIO = 85.6 / 54 // CCCD is an ID-1 card
const OVAL_RATIO = 0.75 // width / height of the face oval

export const CARD_CORNER = 3.18 / 85.6 // ID-1 corner radius, as a share of the width
const CARD_MAX_WIDTH = 480 // px on screen: on a laptop the card sits in the frame, not over it
export const OVAL_SHARE = 0.55 // the oval's height as a share of the viewport

/** The guide shape on screen, centred in a `width` × `height` viewport. */
export function guideRect(
  kind: "card" | "selfie",
  width: number,
  height: number,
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
    h = height * OVAL_SHARE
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
 * `cw` × `ch` viewport. Cover scales the video about its centre, so a centred rect stays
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
