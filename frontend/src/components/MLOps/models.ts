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

export const CHECK_NAME: Record<string, string> = {
  "#2": "Đọc chữ trên thẻ",
  "#4": "Giấy tờ giả",
  "#5": "Khớp khuôn mặt",
  "#6": "Người thật",
  "#7": "Ảnh do AI tạo",
  "#9": "Khuôn mặt trùng",
  "#12": "Rửa tiền",
  "#13": "Loại và mặt giấy tờ",
}

export const MODEL_CARD: Record<string, ModelCard> = {
  "DOC-1": {
    name: "Loại và mặt giấy tờ",
    arch: "EfficientNet-B0 tinh chỉnh",
    checks: ["#13"],
    note: "Nhận diện mẫu tổng hợp, không xác nhận tính thật",
  },
  "aml-1": {
    name: "Phát hiện rửa tiền",
    arch: "XGBoost · cửa sổ 3 ngày + đồ thị",
    checks: ["#12"],
  },
  "FRG-1": {
    name: "Giấy tờ giả, chụp lại",
    arch: "EfficientNet-B0 tinh chỉnh",
    checks: ["#4"],
  },
  insightface: {
    name: "Tìm và nhúng khuôn mặt",
    arch: "SCRFD + ArcFace (buffalo_l)",
    checks: ["#5", "#6", "#9"],
  },
  "LIVE-1": {
    name: "Chống giả mạo thụ động",
    arch: "EfficientNet-B0 tinh chỉnh",
    checks: ["#6"],
  },
  minifasnet: {
    name: "Chống giả mạo thụ động",
    arch: "Silent-Face MiniFASNetV2",
    checks: ["#6"],
    baseline: true,
  },
  communityforensics: {
    name: "Ảnh do AI tạo",
    arch: "CommunityForensics ViT-S",
    checks: ["#7"],
    note: "Chỉ cảnh báo",
  },
  "ocr-1": {
    name: "Đọc chữ trên thẻ",
    arch: "PP-OCRv3 + VieSVTR v7",
    checks: ["#2"],
  },
}
