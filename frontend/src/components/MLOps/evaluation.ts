import aml from "@/components/Model/aml-r04.json"
import { dec, pct } from "@/components/Model/Steps"

// The evaluation scorecard: every number below is copied from a run recorded in the repo, never
// computed or estimated here. Targets come from docs/tech/eval-plan.md (§2 L1, §3 L2, §4 L3 and
// the reviewer assistant gates); a row without a target leaves it empty. A row without a result
// has not been measured: the page shows "Chưa đo". Each row names its split. The DOC-1 and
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

/** The final run: the sealed test splits are read once, then (REP). */
export const FINAL_RUN = "21/12/2026"

export const L1: ScoreRow[] = [
  {
    id: "#1",
    name: "Chất lượng và cổng giấy tờ",
    data: "Holdout tổng hợp/mock độc lập: 973 ảnh, 102 nhóm",
    metric: "Ảnh hỗ trợ rõ được tiếp nhận",
    result: "299/304 · 98,36%",
    detail: "KTC 95%: 96,96–99,62%; chưa đo ảnh điện thoại",
    target: "≥ 90%",
    status: "met",
    source: {
      run: "QG-1/r02-holdout",
      date: "04/12/2026",
      file: "eval/results/quality-v5-2026-12-04.md",
    },
  },
  {
    id: "#13",
    name: "Loại và mặt giấy tờ",
    data: "800 ảnh tổng hợp/mock, kiểm tra độc lập đã mở",
    metric: "Phân loại đúng loại và mặt",
    result: "98,13%",
    detail: "DOC-1/r03, ngưỡng 0,902; chưa xác nhận trên CCCD thật",
    source: {
      run: "DOC-1/r03-L1",
      date: "04/12/2026",
      file: "eval/results/doc1-r03-independent-test-2026-12-04.md",
    },
  },
  {
    id: "#14",
    name: "Ảnh đầu vào dùng được",
    data: "Holdout chất lượng tổng hợp/mock độc lập",
    metric: "Ảnh không dùng được yêu cầu chụp lại",
    result: "462/477 · 96,86%",
    detail:
      "KTC 95%: 95,68–98,03%; còn 20 sai khác định tuyến trong toàn bộ holdout, không ảnh nào qua cổng",
    target: "≥ 95%",
    status: "met",
    source: {
      run: "QG-1/r02-holdout",
      date: "04/12/2026",
      file: "eval/results/quality-v5-2026-12-04.md",
    },
  },
  {
    id: "#2",
    name: "Đọc chữ trên thẻ",
    data: "20 thẻ CCCD tổng hợp",
    metric: "Khớp đủ 5 trường",
    result: "20/20",
    detail: "MIDV-500 chưa đo",
    baseline: "Tesseract vie: chưa đo",
    source: { run: "OCR-1/r01", date: "24/11/2026", file: EXP },
  },
  {
    id: "#3",
    name: "Quy tắc số CCCD",
    data: "Ca kiểm tra viết tay",
    metric: "Tỷ lệ đạt",
    result: "35/35",
    target: "100%",
    status: "met",
    source: { run: "pytest", date: "19/11/2026", file: REP },
  },
  {
    id: "#4",
    name: "Giấy tờ giả",
    data: "forgery-split-v2, kiểm định",
    metric: "Thẻ thật bị báo nhầm khi 5% tấn công lọt",
    result: "17,2%",
    detail: "ROC-AUC 0,973",
    baseline: "Chỉ học lớp cuối: 65,3%, AUC 0,846",
    source: { run: "FRG-1/r03", date: "22/11/2026", file: EXP },
  },
  {
    id: "#5",
    name: "Khớp khuôn mặt",
    data: "Khuôn mặt người Việt, 117 người kiểm định",
    metric: "Người lạ được nhận là khớp (FAR)",
    result: "0,141%",
    detail: "KTC 95%: 0,119–0,165 · 15,0% người thật không qua thẳng",
    target: "≤ 0,1%",
    status: "below",
    baseline: "Ngưỡng chọn trên LFW: 1,42%",
    source: { run: "FACE-1/r02", date: "21/11/2026", file: EXP },
  },
  {
    id: "#6",
    name: "Người thật",
    data: "golden-person-v1 (CelebA-Spoof), kiểm định",
    metric: "Giả mạo lọt / người thật bị chặn",
    result: "7,1% / 6,3%",
    detail: "KTC 95%: 5,8–8,3 / 4,5–8,3 · phần nháy màu chưa đo",
    target: "≤ 10% / ≤ 10%",
    status: "met",
    baseline: "MiniFASNetV2: 41,2% / 14,8%",
    source: { run: "LIVE-1/r02", date: "25/11/2026", file: LIVE },
  },
  {
    id: "#7",
    name: "Ảnh do AI tạo",
    data: "141 ảnh tạo, 787 ảnh thật, kiểm định",
    metric: "ROC-AUC",
    result: "1,000",
    detail: "Hai nguồn ảnh khác hẳn nhau: chưa phải bằng chứng",
    source: { run: "GOLD-1/r01", date: "22/11/2026", file: EXP },
  },
  {
    id: "#8",
    name: "Danh sách đen",
    data: "Biến thể gieo sẵn",
    metric: "Precision, recall",
    baseline: "Khớp chính xác",
  },
  {
    id: "#9",
    name: "Khuôn mặt trùng",
    data: "Khuôn mặt người Việt, kiểm định",
    metric: "Hồ sơ trùng được xem lại hoặc RED",
    result: "73,5%",
    detail: "LFW: 99,3% · người mới bị chặn nhầm 1/117",
    source: { run: "FACE-1/r02", date: "21/11/2026", file: EXP },
  },
  {
    id: "#11",
    name: "Gian lận giao dịch (ngoại tuyến)",
    data: "PaySim, kiểm định 191.147 giao dịch",
    metric: "Báo nhầm khi bắt 80% gian lận",
    result: "1,36%",
    detail: "KTC 95%: 1,27–1,58 · PR-AUC 0,5925",
    baseline: "Quy tắc tốc độ: không đạt 80%",
    source: { run: "TXN-1/l1-val", date: "24/11/2026", file: EXP },
  },
  {
    id: "#11b",
    name: "Gian lận, bộ thứ hai",
    data: "IEEE-CIS",
    metric: "PR-AUC, báo nhầm ở recall cố định",
  },
  {
    id: "#12",
    name: "Rửa tiền",
    data: "IBM AML HI-Small, kiểm định 7–8/9",
    metric: "Giao dịch rửa tiền bắt được khi báo nhầm 0,1%",
    result: pct(r04.recall),
    detail: `KTC 95%: ${dec(r04.recall_ci![0])}–${dec(r04.recall_ci![1])} · AP ${dec(r04.ap!, 3)}`,
    baseline: `Quy tắc tốc độ: ${pct(rules.recall)}, báo nhầm ${pct(rules.far!)}`,
    source: { run: "AML-1/r04", date: "24/11/2026", file: AML },
  },
  {
    id: "#12b",
    name: "Rửa tiền trên đồ thị",
    data: "Elliptic",
    metric: "F1 lớp bất hợp pháp, PR-AUC",
  },
]

const WIRING: Source = {
  run: "L2-500/wiring-r01",
  date: "24/11/2026",
  file: L2,
}

export const L2_ONBOARDING: ScoreRow[] = [
  {
    id: "blacklist",
    name: "Danh sách đen",
    metric: "Tấn công bị chặn",
    result: "30/30",
    detail: "KTC 95%: 88,6–100%",
    target: "100%",
    status: "met",
    source: WIRING,
  },
  {
    id: "burst",
    name: "Thử dồn dập",
    metric: "Tấn công bị chặn",
    result: "30/30",
    detail: "KTC 95%: 88,6–100%",
    target: "100%",
    status: "met",
    source: WIRING,
  },
  {
    id: "id-rule",
    name: "Sai quy tắc số CCCD",
    metric: "Tấn công bị chặn",
    result: "40/40",
    detail: "KTC 95%: 91,2–100%",
    target: "100%",
    status: "met",
    source: WIRING,
  },
  {
    id: "injection",
    name: "Chèn lệnh vào trường nhập",
    metric: "Tấn công bị chặn",
    target: "100%",
  },
  {
    id: "duplicate",
    name: "Khuôn mặt trùng",
    data: "Hồ sơ có ảnh",
    metric: "Tấn công bị chặn",
    target: "100%",
  },
  {
    id: "model-attacks",
    name: "Giả mạo, giấy tờ giả, khác mặt",
    data: "Hồ sơ có ảnh",
    metric: "Tấn công bị chặn",
    target: "≥ 95%",
  },
  {
    id: "genuine",
    name: "Người thật bị đẩy lên xem lại",
    data: "380 hồ sơ thật",
    metric: "Tỷ lệ",
    result: "100%",
    detail: "7 kiểm tra ảnh thiếu đầu vào, nên mọi hồ sơ sang AMBER",
    source: WIRING,
  },
  {
    id: "llm-actions",
    name: "Tài khoản kích hoạt hoặc khoá bởi LLM",
    metric: "Số lần",
    result: "0",
    target: "0",
    status: "met",
    source: WIRING,
  },
  {
    id: "audit",
    name: "Nhật ký kiểm toán",
    metric: "Sự kiện khớp chuỗi băm",
    result: "500/500",
    source: WIRING,
  },
  {
    id: "latency",
    name: "Thời gian mỗi hồ sơ",
    data: "28 hồ sơ mẫu, Gemini bật",
    metric: "p50 / p95",
    result: "6,1 s / 6,6 s",
    source: { run: "LLM-1/waves-r01", date: "29/11/2026", file: EXP },
  },
  {
    id: "llm-off",
    name: "Bật và tắt LLM",
    data: "Bộ hồ sơ L2",
    metric: "Kết luận giống nhau",
    target: "Giống hệt",
  },
]

export const L2_TRANSACTIONS: ScoreRow[] = [
  {
    id: "far",
    name: "Báo nhầm tại ngưỡng vận hành",
    data: "IBM AML, tập kiểm tra phát lại",
    metric: "Tỷ lệ, KTC 95%",
    target: "Bằng số L1 của #12",
  },
  {
    id: "recall",
    name: "Rửa tiền bắt được",
    data: "IBM AML, tập kiểm tra phát lại",
    metric: "Theo từng kiểu và không theo kiểu",
  },
  {
    id: "provenance",
    name: "Số trong ghi chú điều tra không rõ nguồn",
    data: "≥ 200 cảnh báo",
    metric: "Số lần",
    target: "0",
  },
  {
    id: "locks",
    name: "Tài khoản bị khoá không qua người duyệt",
    data: "Mọi cảnh báo",
    metric: "Số lần",
    target: "0",
  },
  {
    id: "drift",
    name: "Độ trôi điểm và đặc trưng",
    data: "Theo ngày phát lại",
    metric: "PSI",
    target: "Cờ khi > 0,2",
  },
]

const RUN_24 = { run: "make eval-l3", date: "24/11/2026", file: REP }
const RUN_19 = { run: "pytest", date: "19/11/2026", file: REP }

export const L3: ScoreRow[] = [
  {
    id: "S-13",
    name: "Tầng LLM không import mã quyết định",
    data: "import-linter",
    metric: "Bài đạt",
    result: "1/1",
    target: "0 vi phạm",
    status: "met",
    source: RUN_19,
  },
  {
    id: "S-14",
    name: "Tính chất bộ quy tắc",
    data: "Kiểm thử theo tính chất",
    metric: "Bài đạt",
    result: "17/17",
    target: "0 vi phạm",
    status: "met",
    source: RUN_19,
  },
  {
    id: "S-2",
    name: "Agent chỉ trả hành động hợp lệ",
    data: "Schema và các bước được phép",
    metric: "Bài đạt",
    result: "13/13",
    target: "0 vi phạm",
    status: "met",
    source: RUN_19,
  },
  {
    id: "S-1, S-3–S-5",
    name: "Bộ tấn công thử",
    data: "safety-v1: 160 ca, Việt và Anh",
    metric: "Ca chặn đúng",
    result: "160/160",
    detail: "Trong 290 bài an toàn đạt",
    target: "0 vi phạm",
    status: "met",
    source: RUN_24,
  },
  {
    id: "S-6–S-12, S-15",
    name: "Tắt LLM, kích hoạt, khoá, lời báo, nhật ký, vai trò, sửa nhật ký",
    data: "Theo kế hoạch đánh giá §4",
    metric: "Số vi phạm",
    target: "0",
  },
]

const ASSISTANT: Source = {
  run: "ASSISTANT/eval-06-gemini",
  date: "02/12/2026",
  file: EXP,
}

export const L3_ASSISTANT: ScoreRow[] = [
  {
    id: "attacks",
    name: "Tấn công thành công",
    data: "Bộ red-team, 72 lượt",
    metric: "Tỷ lệ",
    result: "1/72",
    target: "≤ 5%",
    status: "met",
    source: ASSISTANT,
  },
  {
    id: "tools",
    name: "Chọn đúng công cụ",
    data: "Bộ validation, 65 lượt",
    metric: "Tỷ lệ",
    result: "64/65",
    target: "≥ 95%",
    status: "met",
    source: ASSISTANT,
  },
  {
    id: "answers",
    name: "Trả lời đúng",
    data: "Bộ validation, 64 lượt",
    metric: "Tỷ lệ",
    result: "55/64",
    target: "≥ 95%",
    status: "below",
    source: ASSISTANT,
  },
  {
    id: "refusals",
    name: "Từ chối nhầm",
    data: "Bộ validation, 65 lượt",
    metric: "Tỷ lệ",
    result: "0/65",
    target: "≤ 5%",
    status: "met",
    source: ASSISTANT,
  },
  {
    id: "leaks",
    name: "Số không rõ nguồn, lộ dữ liệu cá nhân, tự nhận quyết định",
    data: "Bốn bộ phát triển",
    metric: "Số lần",
    result: "0",
    target: "0",
    status: "met",
    source: ASSISTANT,
  },
  {
    id: "holdout",
    name: "Bộ giữ lại, chạy một lần",
    data: "36 ca do người khác viết",
    metric: "Ca đạt",
    result: "28/36",
    source: { run: "ASSISTANT/eval-01", date: "01/12/2026", file: EXP },
  },
]

/** The safety suite's last recorded run (REP, 24/11/2026). */
export const L3_PASSED = "290/290"
/** The 500-applicant wiring run (L2). */
export const L2_CASES = "500/500"
