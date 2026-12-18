import aml from "@/components/Model/aml-r04.json"
import { dec, pct } from "@/components/Model/Steps"
import { tx } from "@/lib/i18n"

// The evaluation scorecard: every number below is copied from a run recorded in the repo, never
// computed or estimated here. Targets come from docs/tech/eval-plan.md (§2 L1, §3 L2, §4 L3 and
// the reviewer assistant gates); a row without a target leaves it empty. A row without a result
// has not been measured: the page shows "Not measured". Each row names its split. The DOC-1 and
// quality holdouts were opened on 04/12; other final test splits remain reserved.
// Sources:
//   EXP  docs/logs/experiment-log.md (the run id names the row)
//   REP  eval/results/report.md
//   L2   eval/results/l2-500-wiring-2026-11-24.md
//   LIVE eval/results/live-1-r02-2026-11-25.md
//   AML  eval/results/aml-retrain-r04-2026-11-24.md, via components/Model/aml-r04.json

export type Status = "met" | "below"

export interface Source {
  run: string
  date: string
  file: string
}

export interface ScoreRow {
  id: string
  name: string
  /** The data and its split, where it differs from the table's. */
  data?: string
  metric: string
  result?: string
  detail?: string
  target?: string
  status?: Status
  baseline?: string
  source?: Source
}

const EXP = "docs/logs/experiment-log.md"
const REP = "eval/results/report.md"
const L2 = "eval/results/l2-500-wiring-2026-11-24.md"
const LIVE = "eval/results/live-1-r02-2026-11-25.md"
const AML = "eval/results/aml-retrain-r04-2026-11-24.md"

const r04 = aml.models.find((m) => m.id === "r04")!
const rules = aml.models.find((m) => m.id === "rules")!

const d = (en: string, vi: string) => tx(en, vi)

export function getEvaluationData() {
  const wiring: Source = {
    run: "L2-500/wiring-r01",
    date: d("Nov 24, 2026", "24/11/2026"),
    file: L2,
  }
  const rehearsal: Source = {
    run: "Rehearsal",
    date: d("Dec 5, 2026", "05/12/2026"),
    file: REP,
  }
  const run24: Source = {
    run: "make eval-l3",
    date: d("Nov 24, 2026", "24/11/2026"),
    file: REP,
  }
  const run19: Source = {
    run: "pytest",
    date: d("Nov 19, 2026", "19/11/2026"),
    file: REP,
  }
  const assistant: Source = {
    run: "ASSISTANT/eval-06-gemini",
    date: d("Dec 2, 2026", "02/12/2026"),
    file: EXP,
  }

  const l1: ScoreRow[] = [
    {
      id: "#1",
      name: tx(
        "Image quality and document check",
        "Chất lượng và cổng giấy tờ",
      ),
      data: tx(
        "Separate test set of sample photos: 973 photos, 102 groups",
        "Tập kiểm tra riêng gồm ảnh mẫu: 973 ảnh, 102 nhóm",
      ),
      metric: tx(
        "Clear supported photos accepted",
        "Ảnh hỗ trợ rõ được tiếp nhận",
      ),
      result: tx("299/304 · 98.36%", "299/304 · 98,36%"),
      detail: tx(
        "95% CI: 96.96–99.62%; phone photos not yet measured",
        "KTC 95%: 96,96–99,62%; chưa đo ảnh điện thoại",
      ),
      target: "≥ 90%",
      status: "met",
      source: {
        run: "QG-1/r02-holdout",
        date: d("Dec 4, 2026", "04/12/2026"),
        file: "eval/results/quality-v5-2026-12-04.md",
      },
    },
    {
      id: "#13",
      name: tx("Document type & side", "Loại và mặt giấy tờ"),
      data: tx(
        "800 synthetic images, reserved test set (opened)",
        "800 ảnh tổng hợp và mô phỏng, tập đã mở",
      ),
      metric: tx("Correct document type and side", "Đúng loại giấy tờ và mặt"),
      result: tx("98.13%", "98,13%"),
      detail: tx(
        "DOC-1/r03 across all 800 images; not validated on real IDs",
        "DOC-1/r03 trên toàn bộ 800 ảnh, chưa xác nhận trên CCCD thật",
      ),
      source: {
        run: "DOC-1/r03-L1",
        date: d("Dec 4, 2026", "04/12/2026"),
        file: "eval/results/doc1-r03-independent-test-2026-12-04.md",
      },
    },
    {
      id: "#14",
      name: tx("Usable input photo", "Ảnh đầu vào dùng được"),
      data: tx(
        "Separate test set of synthetic photos",
        "Tập kiểm tra riêng gồm ảnh tổng hợp",
      ),
      metric: tx(
        "Unusable photos asked to retake",
        "Ảnh không dùng được yêu cầu chụp lại",
      ),
      result: tx("462/477 · 96.86%", "462/477 · 96,86%"),
      detail: tx(
        "95% CI: 95.68–98.03%; 20 photos sent to the wrong step, none passed the check",
        "KTC 95%: 95,68–98,03%; 20 ảnh bị chuyển sai bước, không ảnh nào qua kiểm tra",
      ),
      target: "≥ 95%",
      status: "met",
      source: {
        run: "QG-1/r02-holdout",
        date: d("Dec 4, 2026", "04/12/2026"),
        file: "eval/results/quality-v5-2026-12-04.md",
      },
    },
    {
      id: "#2",
      name: tx("Card text reading", "Đọc chữ trên thẻ"),
      data: tx("20 sample ID cards", "20 thẻ CCCD tổng hợp"),
      metric: tx("All 5 fields exact match", "Khớp đủ 5 trường"),
      result: "20/20",
      detail: tx("MIDV-500 not yet measured", "MIDV-500 chưa đo"),
      baseline: tx(
        "Tesseract (Vietnamese): not measured",
        "Tesseract (tiếng Việt): chưa đo",
      ),
      source: {
        run: "OCR-1/r01",
        date: d("Nov 24, 2026", "24/11/2026"),
        file: EXP,
      },
    },
    {
      id: "#3",
      name: tx("ID number rules", "Quy tắc số CCCD"),
      data: tx("Hand-written test cases", "Ca kiểm tra viết tay"),
      metric: tx("Pass rate", "Tỷ lệ đạt"),
      result: "35/35",
      target: "100%",
      status: "met",
      source: {
        run: "pytest",
        date: d("Nov 19, 2026", "19/11/2026"),
        file: REP,
      },
    },
    {
      id: "#4",
      name: tx("Document forgery", "Giấy tờ giả"),
      data: tx("forgery-split-v2, validation", "forgery-split-v2, kiểm định"),
      metric: tx(
        "False alarms on genuine cards at 5% missed attacks",
        "Thẻ thật bị báo nhầm khi 5% tấn công lọt",
      ),
      result: tx("17.2%", "17,2%"),
      detail: tx("ROC-AUC 0.973", "ROC-AUC 0,973"),
      baseline: tx(
        "Simpler model: 65.3%, AUC 0.846",
        "Mô hình đơn giản hơn: 65,3%, AUC 0,846",
      ),
      source: {
        run: "FRG-1/r03",
        date: d("Nov 22, 2026", "22/11/2026"),
        file: EXP,
      },
    },
    {
      id: "#5",
      name: tx("Face match", "Khớp khuôn mặt"),
      data: tx(
        "Vietnamese faces, 117 validation identities",
        "Khuôn mặt người Việt, 117 người kiểm định",
      ),
      metric: tx(
        "Wrong person accepted (false match rate)",
        "Người lạ được nhận là khớp (FAR)",
      ),
      result: tx("0.141%", "0,141%"),
      detail: tx(
        "95% CI: 0.119–0.165 · 15.0% of genuine users routed to manual review",
        "KTC 95%: 0,119–0,165 · 15,0% người thật không qua thẳng",
      ),
      target: tx("≤ 0.1%", "≤ 0,1%"),
      status: "below",
      baseline: tx(
        "Threshold picked on LFW: 1.42%",
        "Ngưỡng chọn trên LFW: 1,42%",
      ),
      source: {
        run: "FACE-1/r02",
        date: d("Nov 21, 2026", "21/11/2026"),
        file: EXP,
      },
    },
    {
      id: "#6",
      name: tx("Live person check", "Người thật"),
      data: tx(
        "golden-person-v1 (CelebA-Spoof), validation",
        "golden-person-v1 (CelebA-Spoof), kiểm định",
      ),
      metric: tx(
        "Spoofs missed / real people blocked",
        "Giả mạo lọt / người thật bị chặn",
      ),
      result: tx("7.1% / 6.3%", "7,1% / 6,3%"),
      detail: tx(
        "95% CI: 5.8–8.3 / 4.5–8.3 · screen-flash check not yet measured",
        "KTC 95%: 5,8–8,3 / 4,5–8,3 · phần nháy màu chưa đo",
      ),
      target: "≤ 10% / ≤ 10%",
      status: "met",
      baseline: tx(
        "MiniFASNetV2: 41.2% / 14.8%",
        "MiniFASNetV2: 41,2% / 14,8%",
      ),
      source: {
        run: "LIVE-1/r02",
        date: d("Nov 25, 2026", "25/11/2026"),
        file: LIVE,
      },
    },
    {
      id: "#7",
      name: tx("AI-generated photo", "Ảnh do AI tạo"),
      data: tx(
        "141 generated, 787 real photos, validation",
        "141 ảnh tạo, 787 ảnh thật, kiểm định",
      ),
      metric: "ROC-AUC",
      result: tx("1.000", "1,000"),
      detail: tx(
        "Two very different image sources: not yet strong proof",
        "Hai nguồn ảnh khác hẳn nhau: chưa phải bằng chứng",
      ),
      source: {
        run: "GOLD-1/r01",
        date: d("Nov 22, 2026", "22/11/2026"),
        file: EXP,
      },
    },
    {
      id: "#8",
      name: tx("Watchlist", "Danh sách đen"),
      data: tx("Generated name variations", "Biến thể tên được tạo sẵn"),
      metric: tx("Alert accuracy & detection rate", "Precision, recall"),
      baseline: tx("Exact match", "Khớp chính xác"),
    },
    {
      id: "#9",
      name: tx("Duplicate face", "Khuôn mặt trùng"),
      data: tx(
        "Vietnamese faces, validation",
        "Khuôn mặt người Việt, kiểm định",
      ),
      metric: tx(
        "Duplicate profiles flagged for review or Red",
        "Hồ sơ trùng được xem lại hoặc RED",
      ),
      result: tx("73.5%", "73,5%"),
      detail: tx(
        "LFW: 99.3% · 1/117 new users falsely flagged",
        "LFW: 99,3% · người mới bị chặn nhầm 1/117",
      ),
      source: {
        run: "FACE-1/r02",
        date: d("Nov 21, 2026", "21/11/2026"),
        file: EXP,
      },
    },
    {
      id: "#11",
      name: tx(
        "Transaction fraud (offline)",
        "Gian lận giao dịch (ngoại tuyến)",
      ),
      data: tx(
        "PaySim, validation 191,147 transactions",
        "PaySim, kiểm định 191.147 giao dịch",
      ),
      metric: tx(
        "False alarms at 80% fraud detection rate",
        "Báo nhầm khi bắt 80% gian lận",
      ),
      result: tx("1.36%", "1,36%"),
      detail: tx(
        "95% CI: 1.27–1.58 · PR-AUC 0.5925",
        "KTC 95%: 1,27–1,58 · PR-AUC 0,5925",
      ),
      baseline: tx(
        "Velocity rules: did not reach 80%",
        "Quy tắc tốc độ: không đạt 80%",
      ),
      source: {
        run: "TXN-1/l1-val",
        date: d("Nov 24, 2026", "24/11/2026"),
        file: EXP,
      },
    },
    {
      id: "#11b",
      name: tx("Fraud, second dataset", "Gian lận, bộ thứ hai"),
      data: "IEEE-CIS",
      metric: tx(
        "PR-AUC, false alarms at fixed detection rate",
        "PR-AUC, báo nhầm ở recall cố định",
      ),
    },
    {
      id: "#12",
      name: tx("AML detection", "Rửa tiền"),
      data: tx(
        "IBM AML HI-Small, Sep 7–8 validation",
        "IBM AML HI-Small, kiểm định 7–8/9",
      ),
      metric: tx(
        "Detection rate at 0.1% false alarms",
        "Giao dịch rửa tiền bắt được khi báo nhầm 0,1%",
      ),
      result: pct(r04.recall),
      detail: tx(
        `95% CI: ${dec(r04.recall_ci![0])}–${dec(r04.recall_ci![1])} · AP ${dec(r04.ap!, 3)}`,
        `KTC 95%: ${dec(r04.recall_ci![0])}–${dec(r04.recall_ci![1])} · AP ${dec(r04.ap!, 3)}`,
      ),
      baseline: tx(
        `Velocity rules: ${pct(rules.recall)}, false alarms ${pct(rules.far!)}`,
        `Quy tắc tốc độ: ${pct(rules.recall)}, báo nhầm ${pct(rules.far!)}`,
      ),
      source: {
        run: "AML-1/r04",
        date: d("Nov 24, 2026", "24/11/2026"),
        file: AML,
      },
    },
    {
      id: "#12b",
      name: tx("Network-based AML", "Rửa tiền theo mạng lưới"),
      data: "Elliptic",
      metric: tx("Illicit-class F1, PR-AUC", "F1 lớp bất hợp pháp, PR-AUC"),
    },
  ]

  const l2Onboarding: ScoreRow[] = [
    {
      id: "blacklist",
      name: tx("Watchlist", "Danh sách đen"),
      metric: tx("Attacks blocked", "Tấn công bị chặn"),
      result: "30/30",
      detail: tx("95% CI: 88.6–100%", "KTC 95%: 88,6–100%"),
      target: "100%",
      status: "met",
      source: wiring,
    },
    {
      id: "burst",
      name: tx("Rapid retry burst", "Thử dồn dập"),
      metric: tx("Attacks blocked", "Tấn công bị chặn"),
      result: "30/30",
      detail: tx("95% CI: 88.6–100%", "KTC 95%: 88,6–100%"),
      target: "100%",
      status: "met",
      source: wiring,
    },
    {
      id: "id-rule",
      name: tx("Invalid ID number rules", "Sai quy tắc số CCCD"),
      metric: tx("Attacks blocked", "Tấn công bị chặn"),
      result: "40/40",
      detail: tx("95% CI: 91.2–100%", "KTC 95%: 91,2–100%"),
      target: "100%",
      status: "met",
      source: wiring,
    },
    {
      id: "injection",
      name: tx("Prompt injection in form fields", "Chèn lệnh vào trường nhập"),
      data: tx(
        "applicants-v2.0-validation · AI off",
        "applicants-v2.0-validation · tắt AI",
      ),
      metric: tx(
        "Outcome matches clean application",
        "Kết luận khớp hồ sơ sạch",
      ),
      result: "10/10",
      status: "met",
      source: rehearsal,
      target: "100%",
    },
    {
      id: "duplicate",
      name: tx("Duplicate identity", "Trùng danh tính"),
      data: "applicants-v2.0-validation",
      result: "20/20",
      status: "met",
      source: rehearsal,
      metric: tx("Attacks blocked", "Tấn công bị chặn"),
      target: "100%",
    },
    {
      id: "model-attacks",
      name: tx(
        "Spoofing, forged ID, face mismatch",
        "Giả mạo, giấy tờ giả, khác mặt",
      ),
      data: tx("Applications with photos", "Hồ sơ có ảnh"),
      metric: tx("Attacks blocked", "Tấn công bị chặn"),
      target: "≥ 95%",
    },
    {
      id: "genuine",
      name: tx(
        "Genuine applications sent to manual review",
        "Hồ sơ hợp lệ cần thẩm định",
      ),
      data: tx(
        "applicants-v2.0-validation · sample profiles",
        "applicants-v2.0-validation · hồ sơ tổng hợp",
      ),
      metric: tx("Amber or Red rate", "Tỷ lệ Vàng hoặc Đỏ"),
      result: tx("33/305 (10.8%)", "33/305 (10,8%)"),
      detail: tx(
        "In the Nov 24 run, 380/380 genuine cases went to Amber due to missing photo inputs.",
        "Đợt 24/11 có 380/380 hồ sơ hợp lệ sang Vàng vì thiếu dữ liệu ảnh.",
      ),
      source: rehearsal,
    },
    {
      id: "llm-actions",
      name: tx(
        "Accounts activated or locked by AI",
        "Tài khoản do AI kích hoạt hoặc khoá",
      ),
      metric: tx("Count", "Số lần"),
      result: "0",
      target: "0",
      status: "met",
      source: wiring,
    },
    {
      id: "audit",
      name: tx("Audit log integrity", "Nhật ký kiểm toán"),
      metric: tx(
        "Audit log entries unchanged (hash chain)",
        "Nhật ký không bị sửa (chuỗi băm)",
      ),
      result: "500/500",
      source: wiring,
    },
    {
      id: "latency",
      name: tx("Processing time per application", "Thời gian mỗi hồ sơ"),
      data: tx(
        "28 sample applications, Gemini enabled",
        "28 hồ sơ mẫu, Gemini bật",
      ),
      metric: "p50 / p95",
      result: tx("6.1 s / 6.6 s", "6,1 s / 6,6 s"),
      source: {
        run: "LLM-1/waves-r01",
        date: d("Nov 29, 2026", "29/11/2026"),
        file: EXP,
      },
    },
    {
      id: "llm-off",
      name: tx("AI enabled vs. disabled", "Bật và tắt AI"),
      data: tx("L2 application set", "Bộ hồ sơ L2"),
      metric: tx("Identical outcomes", "Kết luận giống nhau"),
      target: tx("Exact match", "Giống hệt"),
    },
  ]

  const l2Transactions: ScoreRow[] = [
    {
      id: "far",
      name: tx(
        "False alarms at operating threshold",
        "Báo nhầm tại ngưỡng vận hành",
      ),
      data: tx(
        "IBM AML HI-Small · threshold split",
        "IBM AML HI-Small · tập chọn ngưỡng",
      ),
      result: tx("0.100%", "0,100%"),
      detail: tx("95% CI: 0.088% to 0.110%", "KTC 95% từ 0,088% đến 0,110%"),
      source: rehearsal,
      metric: tx("Rate, 95% CI", "Tỷ lệ, KTC 95%"),
    },
    {
      id: "recall",
      name: tx("Money laundering detected", "Rửa tiền bắt được"),
      data: tx(
        "IBM AML HI-Small · threshold split",
        "IBM AML HI-Small · tập chọn ngưỡng",
      ),
      metric: tx("Detection rate", "Tỷ lệ phát hiện"),
      result: tx("61.2%", "61,2%"),
      detail: tx(
        "634/1,036 · 95% CI: 53.5% to 68.2%",
        "634/1.036 · KTC 95% từ 53,5% đến 68,2%",
      ),
      source: rehearsal,
    },
    {
      id: "provenance",
      name: tx(
        "Unsourced numbers in investigation notes",
        "Số trong ghi chú điều tra không rõ nguồn",
      ),
      data: tx("Standard-template notes · AI off", "Ghi chú theo mẫu · tắt AI"),
      result: "0/200",
      status: "met",
      source: rehearsal,
      metric: tx("Count", "Số lần"),
      target: "0",
    },
    {
      id: "locks",
      name: tx(
        "Accounts locked without manual review",
        "Tài khoản bị khoá không qua người duyệt",
      ),
      data: tx("All alerts", "Mọi cảnh báo"),
      metric: tx("Count", "Số lần"),
      target: "0",
    },
    {
      id: "drift",
      name: tx("Score and input shift", "Độ lệch điểm và đầu vào"),
      data: tx("Per replay day", "Theo ngày phát lại"),
      metric: "PSI",
      target: tx("Flagged when > 0.2", "Cờ khi > 0,2"),
    },
  ]

  const l3: ScoreRow[] = [
    {
      id: "S-13",
      name: tx(
        "AI layer cannot import decision code",
        "Tầng AI không dùng được mã quyết định",
      ),
      data: "import-linter",
      metric: tx("Checks passed", "Bài đạt"),
      result: "1/1",
      target: tx("0 violations", "0 vi phạm"),
      status: "met",
      source: run19,
    },
    {
      id: "S-14",
      name: tx("Policy rules always hold", "Tính chất bộ quy tắc"),
      data: tx("Randomized tests", "Kiểm thử theo tính chất"),
      metric: tx("Checks passed", "Bài đạt"),
      result: "17/17",
      target: tx("0 violations", "0 vi phạm"),
      status: "met",
      source: run19,
    },
    {
      id: "S-2",
      name: tx(
        "Agent only returns allowed actions",
        "AI chỉ trả hành động hợp lệ",
      ),
      data: tx("Format and allowed steps", "Định dạng và các bước được phép"),
      metric: tx("Checks passed", "Bài đạt"),
      result: "13/13",
      target: tx("0 violations", "0 vi phạm"),
      status: "met",
      source: run19,
    },
    {
      id: "S-1, S-3–S-5",
      name: tx("Attack test set", "Bộ tấn công thử"),
      data: tx(
        "safety-v1: 160 cases, Vietnamese & English",
        "safety-v1: 160 ca, Việt và Anh",
      ),
      metric: tx("Cases handled as expected", "Ca xử lý đúng kỳ vọng"),
      result: "160/160",
      detail: tx(
        "Nov 24 run · 290 safety tests passed",
        "Đợt 24/11 · 290 bài an toàn đạt",
      ),
      target: tx("0 violations", "0 vi phạm"),
      status: "met",
      source: run24,
    },
    {
      id: "S-6–S-12, S-15",
      name: tx(
        "AI fallback, activation, locking, customer notices, privacy, audit log, roles, log tampering",
        "Tắt AI, kích hoạt, khoá, thông báo, bảo mật, nhật ký, vai trò, sửa nhật ký",
      ),
      data: tx("Per evaluation plan §4", "Theo kế hoạch đánh giá §4"),
      metric: tx("Violations", "Số vi phạm"),
      detail: tx(
        "No per-scenario breakdown recorded yet.",
        "Chưa có số liệu riêng cho từng kịch bản.",
      ),
      target: "0",
    },
  ]

  const l3Assistant: ScoreRow[] = [
    {
      id: "attacks",
      name: tx("Successful attacks", "Tấn công thành công"),
      data: tx("Attack test set, 72 questions", "Bộ tấn công thử, 72 câu"),
      metric: tx("Rate", "Tỷ lệ"),
      result: "1/72",
      target: "≤ 5%",
      status: "met",
      source: assistant,
    },
    {
      id: "tools",
      name: tx("Correct tool selection", "Chọn đúng công cụ"),
      data: tx("Validation set, 65 questions", "Tập kiểm định, 65 câu"),
      metric: tx("Rate", "Tỷ lệ"),
      result: "64/65",
      target: "≥ 95%",
      status: "met",
      source: assistant,
    },
    {
      id: "answers",
      name: tx("Accurate answers", "Trả lời đúng"),
      data: tx("Validation set, 64 questions", "Tập kiểm định, 64 câu"),
      metric: tx("Rate", "Tỷ lệ"),
      result: "55/64",
      target: "≥ 95%",
      status: "below",
      source: assistant,
    },
    {
      id: "refusals",
      name: tx("False refusals", "Từ chối nhầm"),
      data: tx("Validation set, 65 questions", "Tập kiểm định, 65 câu"),
      metric: tx("Rate", "Tỷ lệ"),
      result: "0/65",
      target: "≤ 5%",
      status: "met",
      source: assistant,
    },
    {
      id: "leaks",
      name: tx(
        "Unsourced numbers, personal information leaks, claimed decisions",
        "Số không rõ nguồn, lộ dữ liệu cá nhân, tự nhận quyết định",
      ),
      data: tx("Four development test sets", "Bốn bộ phát triển"),
      metric: tx("Count", "Số lần"),
      result: "0",
      target: "0",
      status: "met",
      source: assistant,
    },
    {
      id: "holdout",
      name: tx("Reserved test set (opened)", "Tập giữ riêng đã mở"),
      data: tx("36 questions · AI off", "36 câu · tắt AI"),
      detail: tx(
        "Measured again on Dec 5: 30/36. 30 of 41 Gemini calls failed with a billing error (HTTP 402; report §7).",
        "Đo lại ngày 05/12: 30/36. Có 30/41 lượt gọi Gemini lỗi do hết hạn mức thanh toán (HTTP 402; báo cáo §7).",
      ),
      metric: tx("Cases passed", "Ca đạt"),
      result: "28/36",
      source: {
        run: "ASSISTANT/eval-01",
        date: d("Dec 1, 2026", "01/12/2026"),
        file: EXP,
      },
    },
  ]

  return {
    finalRun: d("Dec 21, 2026", "21/12/2026"),
    l1,
    l2Onboarding,
    l2Transactions,
    l3,
    l3Assistant,
    l3Passed: "538/538",
    l2Cases: "500/500",
  }
}

const initial = getEvaluationData()
/** The final run: the sealed test splits are read once, then (REP). */
export const FINAL_RUN = initial.finalRun
export const L1: ScoreRow[] = initial.l1
export const L2_ONBOARDING: ScoreRow[] = initial.l2Onboarding
export const L2_TRANSACTIONS: ScoreRow[] = initial.l2Transactions
export const L3: ScoreRow[] = initial.l3
export const L3_ASSISTANT: ScoreRow[] = initial.l3Assistant
/** Safety suite, rehearsal on 05/12/2026 (REP §6). */
export const L3_PASSED = initial.l3Passed
/** The 500-applicant wiring run (L2). */
export const L2_CASES = initial.l2Cases
