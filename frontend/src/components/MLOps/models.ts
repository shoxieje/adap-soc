// What each pinned model in backend/ekyc/models.yaml is and which check reads it. The API
// (GET /api/v1/system) sends the pins; this map adds the words. Taken from the code that loads
// each model with `PinnedModel.from_registry(...)`:
//   DOC-1               ekyc/checks/document/document_type.py                #13
//   aml-1               ekyc/risk/aml/model.py, risk/replay/config.py        #12
//   FRG-1               ekyc/checks/document/forgery.py                      #4
//   insightface         ekyc/checks/person/faces.py, used by face_match.py,
//                       liveness.py and duplicate.py                         #5, #6, #9
//   LIVE-1              ekyc/checks/person/spoof.py (Live1), liveness.py     #6
//   minifasnet          ekyc/checks/person/spoof.py: the earlier model, kept
//                       as the L1 baseline; liveness.py does not call it     #6 (baseline)
//   communityforensics  ekyc/checks/person/deepfake.py, report-only (R2b)    #7
//   ocr-1               ekyc/checks/document/ocr.py                          #2
// Check numbers and names: docs/tech/architecture.md §4, backend/ekyc/README.md.

import { getLocale, localizedRecord } from "@/lib/i18n"

export interface ModelCard {
  /** What it does, in the reviewer's words. */
  name: string
  /** The network, short. */
  arch: string
  /** The checks that call it, "#5" etc. */
  checks: string[]
  /** One fact the reader needs beside the check, if any. */
  note?: string
  /** Pinned only as the L1 baseline: no check calls it. */
  baseline?: true
}

export const CHECK_NAME: Record<string, string> = localizedRecord({
  "#2": ["Card text reading", "Đọc chữ trên thẻ"],
  "#4": ["Document forgery", "Giấy tờ giả"],
  "#5": ["Face match", "Khớp khuôn mặt"],
  "#6": ["Live person check", "Người thật"],
  "#7": ["AI-generated photo", "Ảnh do AI tạo"],
  "#9": ["Duplicate face", "Khuôn mặt trùng"],
  "#12": ["Money laundering (AML)", "Rửa tiền"],
  "#13": ["Document type & side", "Loại và mặt giấy tờ"],
})

interface LocalizedModelCard {
  name: readonly [en: string, vi: string]
  arch: readonly [en: string, vi: string]
  checks: string[]
  note?: readonly [en: string, vi: string]
  baseline?: true
}

const MODEL_CARD_ENTRIES: Record<string, LocalizedModelCard> = {
  "DOC-1": {
    name: ["Document type & side", "Loại và mặt giấy tờ"],
    arch: ["Fine-tuned EfficientNet-B0", "EfficientNet-B0 tinh chỉnh"],
    checks: ["#13"],
    note: [
      "Trained on sample templates; does not verify authenticity",
      "Nhận diện mẫu tổng hợp, không xác nhận tính thật",
    ],
  },
  "aml-1": {
    name: ["AML risk detection", "Phát hiện rửa tiền"],
    arch: [
      "XGBoost · 3-day window + network graph",
      "XGBoost · cửa sổ 3 ngày + đồ thị",
    ],
    checks: ["#12"],
  },
  "FRG-1": {
    name: ["Document forgery & recapture", "Giấy tờ giả, chụp lại"],
    arch: ["Fine-tuned EfficientNet-B0", "EfficientNet-B0 tinh chỉnh"],
    checks: ["#4"],
  },
  insightface: {
    name: ["Face detection & matching", "Tìm và nhúng khuôn mặt"],
    arch: ["SCRFD + ArcFace (buffalo_l)", "SCRFD + ArcFace (buffalo_l)"],
    checks: ["#5", "#6", "#9"],
  },
  "LIVE-1": {
    name: ["Live person check from video frames", "Chống giả mạo thụ động"],
    arch: ["Fine-tuned EfficientNet-B0", "EfficientNet-B0 tinh chỉnh"],
    checks: ["#6"],
  },
  minifasnet: {
    name: ["Live person check from video frames", "Chống giả mạo thụ động"],
    arch: ["Silent-Face MiniFASNetV2", "Silent-Face MiniFASNetV2"],
    checks: ["#6"],
    baseline: true,
  },
  communityforensics: {
    name: ["AI-generated photo detection", "Ảnh do AI tạo"],
    arch: ["CommunityForensics ViT-S", "CommunityForensics ViT-S"],
    checks: ["#7"],
    note: ["Advisory flag only", "Chỉ cảnh báo"],
  },
  "ocr-1": {
    name: ["Card text reading", "Đọc chữ trên thẻ"],
    arch: ["PP-OCRv3 + VieSVTR v7", "PP-OCRv3 + VieSVTR v7"],
    checks: ["#2"],
  },
}

function resolveModelCard(entry: LocalizedModelCard): ModelCard {
  const i = getLocale() === "vi" ? 1 : 0
  return {
    name: entry.name[i],
    arch: entry.arch[i],
    checks: entry.checks,
    ...(entry.note ? { note: entry.note[i] } : {}),
    ...(entry.baseline ? { baseline: true } : {}),
  }
}

export const MODEL_CARD: Record<string, ModelCard> = new Proxy(
  {} as Record<string, ModelCard>,
  {
    get(_t, prop) {
      if (typeof prop !== "string") return undefined
      const entry = MODEL_CARD_ENTRIES[prop]
      return entry ? resolveModelCard(entry) : undefined
    },
    has(_t, prop) {
      return typeof prop === "string" && prop in MODEL_CARD_ENTRIES
    },
    ownKeys() {
      return Object.keys(MODEL_CARD_ENTRIES)
    },
    getOwnPropertyDescriptor(_t, prop) {
      if (typeof prop === "string" && prop in MODEL_CARD_ENTRIES) {
        return {
          enumerable: true,
          configurable: true,
          value: resolveModelCard(MODEL_CARD_ENTRIES[prop]),
        }
      }
      return undefined
    },
  },
)
