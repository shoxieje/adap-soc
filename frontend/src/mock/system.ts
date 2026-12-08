import type { SystemInfo } from "@/client"
import { MOCK_LLM_MODEL } from "./trace"

// The pinned models as backend/ekyc/models.yaml lists them; the real API reads the file.
const pin = (model_id: string, name: string, sha256: string) => ({
  name,
  sha256,
  triton_name: `${model_id}-${name.replace(/\.[^.]+$/, "")}-${sha256.slice(0, 12)}`,
})

export function mockSystem(): SystemInfo {
  return {
    environment: "development",
    policy_version: "v3+mock00000000",
    // the mock's traces bill their AI calls to this model, so the page says it is on
    llm_provider: "gemini",
    llm_model: MOCK_LLM_MODEL,
    inference_backend: "local",
    models: [
      {
        model_id: "DOC-1",
        run: "r03",
        stage: "active",
        c1_threshold: null,
        files: [
          pin(
            "DOC-1",
            "model.onnx",
            "72235e27f6361d8ab506d9be47a35610defb1db0f461603bdfe1b5ed23c979f2",
          ),
        ],
      },
      {
        model_id: "aml-1",
        run: "r04",
        stage: "active",
        c1_threshold: 0.05291630327701569,
        files: [
          pin(
            "aml-1",
            "model.json",
            "69eaeb75c28dc3663c8c99e4e6a381ed1a18f0d638417d7d9fc3d5c5328ee06b",
          ),
        ],
      },
      {
        model_id: "FRG-1",
        run: "r03",
        stage: "active",
        c1_threshold: null,
        files: [
          pin(
            "FRG-1",
            "model.onnx",
            "081894764f08ac692f8a7d52e5b03760751a6ce65b252fffccf30c257c347830",
          ),
        ],
      },
      {
        model_id: "insightface",
        run: "buffalo_l",
        stage: "active",
        c1_threshold: null,
        files: [
          pin(
            "insightface",
            "det_10g.onnx",
            "5838f7fe053675b1c7a08b633df49e7af5495cee0493c7dcf6697200b85b5b91",
          ),
          pin(
            "insightface",
            "w600k_r50.onnx",
            "4c06341c33c2ca1f86781dab0e829f88ad5b64be9fba56e56bc9ebdefc619e43",
          ),
        ],
      },
      {
        model_id: "minifasnet",
        run: "v2",
        stage: "active",
        c1_threshold: null,
        files: [
          pin(
            "minifasnet",
            "MiniFASNetV2.onnx",
            "b32929adc2d9c34b9486f8c4c7bc97c1b69bc0ea9befefc380e4faae4e463907",
          ),
        ],
      },
      {
        model_id: "LIVE-1",
        run: "r02",
        stage: "active",
        c1_threshold: null,
        files: [
          pin(
            "LIVE-1",
            "model.onnx",
            "9c43c2043ff7e204d1b8f1855da342c8a8306bd0495f9c0289219b33eba64c3f",
          ),
        ],
      },
      {
        model_id: "communityforensics",
        run: "vit-s-384",
        stage: "active",
        c1_threshold: null,
        files: [
          pin(
            "communityforensics",
            "model.onnx",
            "a42c7d740fbb345ba9a26d469b22f301d73089ce3c6da993877ed2b6965a8ba1",
          ),
        ],
      },
      {
        model_id: "ocr-1",
        run: "ppocrv3-viesvtr-v7",
        stage: "active",
        c1_threshold: null,
        files: [
          pin(
            "ocr-1",
            "det.onnx",
            "ee40e80071ba3a320d4efda75f3e22047a7d049e9bf7bcaaf9daea23fc21b935",
          ),
          pin(
            "ocr-1",
            "viesvtr_v7.onnx",
            "da8dc9cac938472d97373e7eb88768e7e4e98300c4c4687c3766fbcb29d36b5e",
          ),
        ],
      },
    ],
  }
}
