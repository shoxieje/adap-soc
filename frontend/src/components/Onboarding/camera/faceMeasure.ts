// From a FaceLandmarker result and the video frame to a FaceSample: pose, framing, light on
// the face (not on the wall behind it), face sharpness and the soft occlusion cues.
// Light, sharpness and occlusion read a few small canvases (≤ 3 ms on a phone, an estimate).

import {
  FaceLandmarker,
  type FaceLandmarkerResult,
} from "@mediapipe/tasks-vision"

import {
  FACE_THRESHOLDS,
  type FaceLight,
  type FaceSample,
  faceWidth,
  framing,
  LM,
  pose,
} from "./faceHints"
import {
  exposure,
  type Point,
  percentile,
  type Rect,
  tenengrad,
  toGray,
} from "./pixels"

const FACE_PX = 96
const BG_PX = 64
const INTEROCULAR_PX = 64
const JAW_HISTORY = 8 // ~1 s of samples

/** The face-oval connections chained into one polygon of landmark indices. */
function chain(connections: { start: number; end: number }[]): number[] {
  const next = new Map(connections.map((c) => [c.start, c.end]))
  const out: number[] = []
  if (!connections.length) return out
  const first = connections[0].start
  let at: number | undefined = first
  while (at !== undefined && out.length <= connections.length) {
    out.push(at)
    at = next.get(at)
    if (at === first) break
  }
  return out
}

const OVAL = chain(FaceLandmarker.FACE_LANDMARKS_FACE_OVAL)
const indices = (c: { start: number; end: number }[]) => [
  ...new Set(c.flatMap((x) => [x.start, x.end])),
]
const RIGHT_EYE = indices(FaceLandmarker.FACE_LANDMARKS_RIGHT_EYE)
const LEFT_EYE = indices(FaceLandmarker.FACE_LANDMARKS_LEFT_EYE)
const LIPS = indices(FaceLandmarker.FACE_LANDMARKS_LIPS)

function canvas(w: number, h: number) {
  const c = document.createElement("canvas")
  c.width = w
  c.height = h
  const ctx = c.getContext("2d", { willReadFrequently: true })!
  return { c, ctx }
}

function box(
  face: Point[],
  ids: number[],
  toCanvas: (p: Point) => Point,
): Rect {
  let minX = Number.POSITIVE_INFINITY
  let minY = Number.POSITIVE_INFINITY
  let maxX = Number.NEGATIVE_INFINITY
  let maxY = Number.NEGATIVE_INFINITY
  for (const i of ids) {
    const p = toCanvas(face[i])
    minX = Math.min(minX, p.x)
    minY = Math.min(minY, p.y)
    maxX = Math.max(maxX, p.x)
    maxY = Math.max(maxY, p.y)
  }
  return { x: minX, y: minY, w: maxX - minX, h: maxY - minY }
}

/** Mean luma, luma std and mean (Cb, Cr) of a rect of an RGBA buffer `w` wide. */
function regionStats(rgba: Uint8ClampedArray, w: number, h: number, r: Rect) {
  let n = 0
  let sum = 0
  let sq = 0
  let cb = 0
  let cr = 0
  for (let y = Math.max(0, Math.floor(r.y)); y < Math.min(h, r.y + r.h); y++) {
    for (
      let x = Math.max(0, Math.floor(r.x));
      x < Math.min(w, r.x + r.w);
      x++
    ) {
      const i = (y * w + x) * 4
      if (rgba[i + 3] === 0) continue
      const R = rgba[i]
      const G = rgba[i + 1]
      const B = rgba[i + 2]
      const Y = 0.299 * R + 0.587 * G + 0.114 * B
      sum += Y
      sq += Y * Y
      cb += 128 - 0.168736 * R - 0.331264 * G + 0.5 * B
      cr += 128 + 0.5 * R - 0.418688 * G - 0.081312 * B
      n++
    }
  }
  if (!n) return { mean: 0, std: 0, cb: 128, cr: 128 }
  const mean = sum / n
  return {
    mean,
    std: Math.sqrt(Math.max(0, sq / n - mean * mean)),
    cb: cb / n,
    cr: cr / n,
  }
}

export class FaceMeasurer {
  private face = canvas(FACE_PX, FACE_PX)
  private bg = canvas(BG_PX, BG_PX)
  private sharp = canvas(1, 1)
  private jaw: number[] = []

  measure(
    result: FaceLandmarkerResult,
    video: HTMLVideoElement,
    oval: Rect,
  ): FaceSample {
    const faces = result.faceLandmarks.length
    const empty: FaceSample = {
      faces,
      secondFace: false,
      framing: null,
      pose: null,
      light: null,
      sharpness: null,
      blink: null,
      jawOpen: null,
      sunglasses: false,
      mask: false,
    }
    if (!faces) return empty
    const vw = video.videoWidth
    const vh = video.videoHeight
    const lm: Point[] = result.faceLandmarks[0]
    const secondFace =
      faces > 1 &&
      faceWidth(result.faceLandmarks[1]) >=
        FACE_THRESHOLDS.secondFace * faceWidth(lm)
    const matrix = result.facialTransformationMatrixes?.[0]?.data ?? null
    const shapes = new Map(
      (result.faceBlendshapes?.[0]?.categories ?? []).map((c) => [
        c.categoryName,
        c.score,
      ]),
    )
    const blink = shapes.size
      ? Math.max(
          shapes.get("eyeBlinkLeft") ?? 0,
          shapes.get("eyeBlinkRight") ?? 0,
        )
      : null
    const jawOpen = shapes.get("jawOpen") ?? null
    if (jawOpen !== null) {
      this.jaw.push(jawOpen)
      if (this.jaw.length > JAW_HISTORY) this.jaw.shift()
    }

    const facePose = pose(lm, matrix, vw, vh)
    const { light, sunglasses, maskColour } = this.light(lm, video, vw, vh)
    const jawStill =
      this.jaw.length === JAW_HISTORY &&
      Math.max(...this.jaw) - Math.min(...this.jaw) < 0.02

    return {
      faces,
      secondFace,
      framing: framing(lm, oval, vw, vh),
      pose: facePose,
      light,
      sharpness: this.sharpness(lm, video, vw, vh),
      blink,
      jawOpen,
      sunglasses,
      mask: maskColour && jawStill,
    }
  }

  private light(lm: Point[], video: HTMLVideoElement, vw: number, vh: number) {
    // The face box in video pixels, a little wider than the landmarks.
    let minX = 1
    let minY = 1
    let maxX = 0
    let maxY = 0
    for (const p of lm) {
      minX = Math.min(minX, p.x)
      minY = Math.min(minY, p.y)
      maxX = Math.max(maxX, p.x)
      maxY = Math.max(maxY, p.y)
    }
    const fb = {
      x: minX * vw,
      y: minY * vh,
      w: (maxX - minX) * vw,
      h: (maxY - minY) * vh,
    }
    const toCanvas = (p: Point): Point => ({
      x: ((p.x * vw - fb.x) / fb.w) * FACE_PX,
      y: ((p.y * vh - fb.y) / fb.h) * FACE_PX,
    })

    // Face pixels only: the oval polygon as a clip path.
    const { ctx } = this.face
    ctx.clearRect(0, 0, FACE_PX, FACE_PX)
    ctx.save()
    ctx.beginPath()
    OVAL.forEach((i, k) => {
      const p = toCanvas(lm[i])
      if (k === 0) ctx.moveTo(p.x, p.y)
      else ctx.lineTo(p.x, p.y)
    })
    ctx.closePath()
    ctx.clip()
    ctx.drawImage(video, fb.x, fb.y, fb.w, fb.h, 0, 0, FACE_PX, FACE_PX)
    ctx.restore()
    const rgba = ctx.getImageData(0, 0, FACE_PX, FACE_PX).data

    // Split along the forehead–chin line; the applicant's left is the side of landmark 263.
    const top = toCanvas(lm[LM.forehead])
    const bottom = toCanvas(lm[LM.chin])
    const side = (x: number, y: number) =>
      Math.sign(
        (bottom.x - top.x) * (y - top.y) - (bottom.y - top.y) * (x - top.x),
      )
    const leftEye = toCanvas(lm[LM.leftEyeOuter])
    const leftSign = side(leftEye.x, leftEye.y)
    const values: number[] = []
    let left = 0
    let nl = 0
    let right = 0
    let nr = 0
    for (let y = 0; y < FACE_PX; y++) {
      for (let x = 0; x < FACE_PX; x++) {
        const i = (y * FACE_PX + x) * 4
        if (rgba[i + 3] < 255) continue
        const v = 0.299 * rgba[i] + 0.587 * rgba[i + 1] + 0.114 * rgba[i + 2]
        values.push(v)
        if (side(x, y) === leftSign) {
          left += v
          nl++
        } else {
          right += v
          nr++
        }
      }
    }
    const e = exposure(values)
    const p5 = percentile(values, 0.05)
    const p95 = percentile(values, 0.95)

    // Background: the frame outside the face box × 1.3, at 64 px.
    const bh = Math.max(1, Math.round((BG_PX * vh) / vw))
    this.bg.c.height = bh
    this.bg.ctx.drawImage(video, 0, 0, BG_PX, bh)
    const bg = this.bg.ctx.getImageData(0, 0, BG_PX, bh).data
    const s = BG_PX / vw
    const cx = (fb.x + fb.w / 2) * s
    const cy = (fb.y + fb.h / 2) * s
    const hw = fb.w * s * 0.65
    const hh = fb.h * s * 0.65
    const bgValues: number[] = []
    for (let y = 0; y < bh; y++) {
      for (let x = 0; x < BG_PX; x++) {
        if (Math.abs(x - cx) < hw && Math.abs(y - cy) < hh) continue
        const i = (y * BG_PX + x) * 4
        bgValues.push(0.299 * bg[i] + 0.587 * bg[i + 1] + 0.114 * bg[i + 2])
      }
    }

    const light: FaceLight = {
      shadows:
        values.filter((v) => v <= FACE_THRESHOLDS.shadowPixel).length /
        (values.length || 1),
      highlights:
        values.filter((v) => v >= FACE_THRESHOLDS.highlightPixel).length /
        (values.length || 1),
      spread: p95 - p5,
      median: e.median,
      sideRatio: nl && nr ? left / nl / (right / nr || 1) : 1,
      background: percentile(bgValues, 0.75),
    }

    // Soft occlusion cues. Sunglasses: dark, flat eye regions next to the cheeks.
    const cheekBox = (i: number): Rect => {
      const p = toCanvas(lm[i])
      return { x: p.x - 3, y: p.y - 3, w: 6, h: 6 }
    }
    const cheeks = [cheekBox(LM.rightCheek), cheekBox(LM.leftCheek)].map((r) =>
      regionStats(rgba, FACE_PX, FACE_PX, r),
    )
    const cheekLuma = (cheeks[0].mean + cheeks[1].mean) / 2
    const eyes = [RIGHT_EYE, LEFT_EYE].map((ids) =>
      regionStats(rgba, FACE_PX, FACE_PX, box(lm, ids, toCanvas)),
    )
    // Only with enough light to judge: in a dim room every eye region is dark and flat.
    const sunglasses =
      cheekLuma >= 70 &&
      eyes.every(
        (eye) =>
          eye.mean < FACE_THRESHOLDS.sunglasses * cheekLuma && eye.std < 12,
      )
    // Mask: the lower face's colour differs from the cheeks' (plus a still mouth, by the caller).
    const lips = box(lm, LIPS, toCanvas)
    const lower = regionStats(rgba, FACE_PX, FACE_PX, {
      x: lips.x - lips.w * 0.3,
      y: lips.y - lips.h * 0.3,
      w: lips.w * 1.6,
      h: lips.h * 1.6,
    })
    const cheekCb = (cheeks[0].cb + cheeks[1].cb) / 2
    const cheekCr = (cheeks[0].cr + cheeks[1].cr) / 2
    const maskColour =
      Math.hypot(lower.cb - cheekCb, lower.cr - cheekCr) >
      FACE_THRESHOLDS.maskChroma
    return { light, sunglasses, maskColour }
  }

  /** Normalised Tenengrad of the eye-to-mouth box, resampled to 64 px between the eyes. */
  private sharpness(
    lm: Point[],
    video: HTMLVideoElement,
    vw: number,
    vh: number,
  ): number {
    const a = lm[LM.rightEyeOuter]
    const b = lm[LM.leftEyeOuter]
    const eyeDist = Math.hypot((b.x - a.x) * vw, (b.y - a.y) * vh)
    if (eyeDist < 8) return 0
    const mouthY = ((lm[LM.upperLip].y + lm[LM.lowerLip].y) / 2) * vh
    const x = Math.min(a.x, b.x) * vw
    const y = Math.min(a.y, b.y) * vh - eyeDist * 0.2
    const w = eyeDist
    const h = Math.max(1, mouthY - y)
    const scale = INTEROCULAR_PX / eyeDist
    const cw = Math.max(3, Math.round(w * scale))
    const ch = Math.max(3, Math.round(h * scale))
    this.sharp.c.width = cw
    this.sharp.c.height = ch
    this.sharp.ctx.drawImage(video, x, y, w, h, 0, 0, cw, ch)
    const gray = toGray(this.sharp.ctx.getImageData(0, 0, cw, ch).data)
    return tenengrad(gray, cw, ch)
  }
}
