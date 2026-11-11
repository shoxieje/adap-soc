// Puts the MediaPipe files the selfie step needs under public/mediapipe/ (git-ignored):
// the WASM runtime from the installed @mediapipe/tasks-vision, and the face landmarker
// model, downloaded once and checked against its pinned SHA-256 (model registry CAP-1).
// Runs before `vite` and `vite build`; does nothing when the files are already there.

import { createHash } from "node:crypto"
import {
  copyFile,
  mkdir,
  readFile,
  rename,
  stat,
  writeFile,
} from "node:fs/promises"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"

const MODEL_URL =
  "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
const MODEL_SHA256 =
  "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
const WASM_FILES = [
  "vision_wasm_internal.js",
  "vision_wasm_internal.wasm",
  "vision_wasm_nosimd_internal.js",
  "vision_wasm_nosimd_internal.wasm",
]

const out = fileURLToPath(new URL("../public/mediapipe", import.meta.url))
const exists = (path: string) =>
  stat(path).then(
    () => true,
    () => false,
  )
const sha256 = (data: Uint8Array) =>
  createHash("sha256").update(data).digest("hex")

const wasmSource = join(
  dirname(fileURLToPath(import.meta.resolve("@mediapipe/tasks-vision"))),
  "wasm",
)
await mkdir(join(out, "wasm"), { recursive: true })
for (const file of WASM_FILES) {
  await copyFile(join(wasmSource, file), join(out, "wasm", file))
}

const model = join(out, "face_landmarker.task")
if (!(await exists(model)) || sha256(await readFile(model)) !== MODEL_SHA256) {
  const response = await fetch(MODEL_URL)
  if (!response.ok) throw new Error(`model download failed: ${response.status}`)
  const data = new Uint8Array(await response.arrayBuffer())
  const got = sha256(data)
  if (got !== MODEL_SHA256) {
    throw new Error(
      `model checksum mismatch: expected ${MODEL_SHA256}, got ${got}`,
    )
  }
  await writeFile(`${model}.part`, data)
  await rename(`${model}.part`, model)
  console.log("fetched face_landmarker.task")
}
