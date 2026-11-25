// CAP-2 (D-033): the card's corners from a trained model, the first of the two detectors.
// GUIDANCE ONLY: never uploaded (#1 finds the card itself).
//
// DocCornerNet LEAN (MIT, 1.9 MB, 224 × 224 input), trained on DocCornerDataset (48k photos,
// incl. MIDV-500/2019 ID-card videos), run by scanic on a minimal ONNX Runtime Web build.
// Measured on 302 real ID-card photos of that dataset's test split, framed as the guide frames
// them (2026-11-23): corners within 5% of the card width on 68%, within 10% on 78%, against
// 20% for the line detector; 0 false finds on 246 crops of photos without a card. It misses a
// card held in front of a face, so the line detector (cardDetect) stays as the fallback.
//
// The files come from the installed scanic-ml package through Vite's `?url`: the same paths in
// dev and build, no copy step, and never a third-party request.

import { scanDocument } from "scanic"
import model from "scanic-ml/dist/doccornernet_lean.ort?url"
import ortMjs from "scanic-ml/dist/ort-wasm-simd-threaded.mjs?url"
import ortWasm from "scanic-ml/dist/ort-wasm-simd-threaded.wasm?url"

import type { Point } from "./pixels"

export const MIN_MODEL_SCORE = 0.5 // P(document present): 0 false finds on 246 crops

const OPTIONS = {
  detector: "ml" as const,
  // ORT accepts the two file URLs as an object; scanic passes the value through unchanged.
  ml: {
    modelUrl: model,
    wasmPaths: { mjs: ortMjs, wasm: ortWasm } as unknown as string,
  },
}

export interface ModelQuad {
  corners: [Point, Point, Point, Point] // TL, TR, BR, BL in the image passed in
  score: number
}

let loading: Promise<void> | null = null

/** Loads the model once (3.4 MB); rejects when this browser cannot run it. */
export function loadCardModel(): Promise<void> {
  loading ??= (async () => {
    const blank = document.createElement("canvas")
    blank.width = 32
    blank.height = 32
    await scanDocument(blank, OPTIONS)
  })()
  loading.catch(() => {
    loading = null
  })
  return loading
}

/** The card in `image`, or null below MIN_MODEL_SCORE. Best on a tight crop of the guide. */
export async function detectWithModel(
  image: HTMLCanvasElement,
): Promise<ModelQuad | null> {
  const r = await scanDocument(image, OPTIONS)
  const c = r.corners
  if (!c || r.score == null || r.score < MIN_MODEL_SCORE) return null
  return {
    corners: [c.topLeft, c.topRight, c.bottomRight, c.bottomLeft],
    score: r.score,
  }
}
