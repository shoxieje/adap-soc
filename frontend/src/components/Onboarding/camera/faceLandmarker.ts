import { FaceLandmarker, FilesetResolver } from "@mediapipe/tasks-vision"

// Served from our own origin (public/mediapipe/, fetched by scripts/fetch-mediapipe.ts):
// no request to a third party, and the model is pinned by its SHA-256.
const WASM_PATH = "/mediapipe/wasm"
const MODEL_PATH = "/mediapipe/face_landmarker.task"

let loading: Promise<FaceLandmarker> | null = null

/**
 * One FaceLandmarker for the page, created on first use. GPU when the browser offers it,
 * otherwise CPU. Runs on the main thread at the sampling rate (~8 fps); move it to a web
 * worker if low-end phones stutter.
 */
export function loadFaceLandmarker(): Promise<FaceLandmarker> {
  loading ??= (async () => {
    const fileset = await FilesetResolver.forVisionTasks(WASM_PATH)
    const create = (delegate: "GPU" | "CPU") =>
      FaceLandmarker.createFromOptions(fileset, {
        baseOptions: { modelAssetPath: MODEL_PATH, delegate },
        runningMode: "VIDEO",
        numFaces: 2, // enough to tell "only you in the frame"
      })
    try {
      return await create("GPU")
    } catch {
      return await create("CPU")
    }
  })()
  loading.catch(() => {
    loading = null // allow a retry on the next selfie step
  })
  return loading
}
