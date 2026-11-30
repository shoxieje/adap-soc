// MOCK DATA, synthetic only: no real names, ID numbers or faces.
// The types mirror backend/ekyc/contracts (check.py, decision.py, case.py).
// When the HITL API lands they are replaced by the generated client in src/client/.

export type CheckStatus = "pass" | "grey" | "fail" | "hard_fail" | "error"
export type Direction = "higher_is_safer" | "higher_is_riskier"
export type Outcome = "GREEN" | "AMBER" | "RED"

export interface CheckResult {
  check: string
  score: number | null
  direction: Direction
  threshold: number | null
  grey_zone: [number, number] | null
  status: CheckStatus
  reasons: string[]
  evidence: Record<string, unknown>
  model_version: string
  latency_ms: number
}

/** Why a case is AMBER or RED, for the reviewer (decision.py `Flag`). */
export type Flag =
  | "BLACKLISTED"
  | "DUPLICATE_IDENTITY"
  | "FORGED_DOCUMENT"
  | "ID_RULE_VIOLATION"
  | "FACE_MISMATCH"
  | "SPOOF_SUSPECTED"
  | "DEEPFAKE_SUSPECTED"
  | "SUSPICIOUS_ATTEMPTS"
  | "RETRY_EXHAUSTED"
  | "OCR_UNCERTAIN"
  | "CHECK_ERROR"
  | "CHECK_MISSING"

export interface RuleHit {
  rule: string
  inputs: Record<string, number | string | boolean | null>
  effect: Outcome | "request_retake" | "alert"
  flag: Flag | null
}

export interface Decision {
  case_id: string
  outcome: Outcome
  label: string // short deterministic reason for the colour, reviewer-only
  decided_by: "policy" | "reviewer"
  rule_trace: RuleHit[]
  flags: Flag[] // one per reason, RED reasons first; empty exactly when GREEN
  policy_version: string
}

export interface Case {
  case_id: string
  kind: "onboarding" | "transaction_alert"
  status: "open" | "in_review" | "decided"
  opened_at: string
  applicant_id: string | null
  assigned_to: string | null
}

/** What the case view shows: a case, its check results, the policy decision, the AI note. */
export interface MockCase {
  case: Case
  maskedId: string // last 3 digits only
  results: CheckResult[]
  decision: Decision
  explanation: string // AI-written, non-binding
}

/** Onboarding checks #1-#10, in the order of ekyc/checks/registry.py. */
export const CHECKS: { name: string; number: number; label: string }[] = [
  { name: "quality_gate", number: 1, label: "Quality gate" },
  { name: "ocr", number: 2, label: "OCR" },
  { name: "cccd_rules", number: 3, label: "CCCD rules" },
  { name: "forgery", number: 4, label: "Forgery / recapture" },
  { name: "blacklist", number: 8, label: "Blacklist" },
  { name: "face_match", number: 5, label: "Face match" },
  { name: "liveness", number: 6, label: "Liveness" },
  { name: "deepfake", number: 7, label: "Deepfake" },
  { name: "duplicate_face", number: 9, label: "Duplicate face" },
  { name: "attempt_pattern", number: 10, label: "Attempt pattern" },
]

export const FLAG_LABEL: Record<Flag, string> = {
  BLACKLISTED: "Blacklisted",
  DUPLICATE_IDENTITY: "Duplicate identity",
  FORGED_DOCUMENT: "Forged document",
  ID_RULE_VIOLATION: "ID rule violation",
  FACE_MISMATCH: "Face mismatch",
  SPOOF_SUSPECTED: "Spoof suspected",
  DEEPFAKE_SUSPECTED: "Deepfake suspected",
  SUSPICIOUS_ATTEMPTS: "Suspicious attempts",
  RETRY_EXHAUSTED: "Retakes used up",
  OCR_UNCERTAIN: "OCR uncertain",
  CHECK_ERROR: "Check error",
  CHECK_MISSING: "Check missing",
}

const DECISION_LABEL: Record<Flag, string> = {
  BLACKLISTED: "Trùng khớp danh sách đen",
  DUPLICATE_IDENTITY: "Khuôn mặt trùng với hồ sơ khác",
  FORGED_DOCUMENT: "Nghi ngờ giấy tờ giả hoặc chụp lại",
  ID_RULE_VIOLATION: "Thông tin giấy tờ không hợp lệ",
  FACE_MISMATCH: "Khuôn mặt không khớp hoặc chưa đủ tin cậy",
  SPOOF_SUSPECTED: "Nghi ngờ giả mạo khuôn mặt",
  DEEPFAKE_SUSPECTED: "Nghi ngờ ảnh khuôn mặt tổng hợp",
  SUSPICIOUS_ATTEMPTS: "Số lần thử có dấu hiệu bất thường",
  RETRY_EXHAUSTED: "Ảnh giấy tờ chưa đạt chất lượng",
  OCR_UNCERTAIN: "Thông tin OCR chưa đủ tin cậy",
  CHECK_ERROR: "Không thể hoàn tất một bước kiểm tra",
  CHECK_MISSING: "Thiếu kết quả kiểm tra bắt buộc",
}

const POLICY_VERSION = "v1-draft+mock"

// [score, direction, threshold, grey_zone] of a passing result per check. Made-up numbers.
const PASSING: Record<
  string,
  [number | null, Direction, number | null, [number, number] | null]
> = {
  quality_gate: [0.91, "higher_is_safer", 0.6, null],
  ocr: [0.94, "higher_is_safer", 0.8, [0.75, 0.85]],
  cccd_rules: [null, "higher_is_safer", null, null],
  forgery: [0.08, "higher_is_riskier", 0.5, [0.4, 0.6]],
  blacklist: [0.12, "higher_is_riskier", 0.85, [0.75, 0.9]],
  face_match: [0.82, "higher_is_safer", 0.6, [0.55, 0.65]],
  liveness: [0.95, "higher_is_safer", 0.7, [0.65, 0.75]],
  deepfake: [0.05, "higher_is_riskier", 0.5, [0.4, 0.6]],
  duplicate_face: [0.21, "higher_is_riskier", 0.7, [0.65, 0.75]],
  attempt_pattern: [0.1, "higher_is_riskier", 0.6, null],
}

function results(
  overrides: Record<string, Partial<CheckResult>> = {},
): CheckResult[] {
  return CHECKS.map(({ name }) => {
    const [score, direction, threshold, grey_zone] = PASSING[name]
    return {
      check: name,
      score,
      direction,
      threshold,
      grey_zone,
      status: "pass",
      reasons: [],
      evidence: {},
      model_version: "stub-0",
      latency_ms: 40,
      ...overrides[name],
    }
  })
}

function mockCase(
  n: number,
  minutesAgo: number,
  outcome: Outcome,
  trace: RuleHit[],
  overrides: Record<string, Partial<CheckResult>>,
  explanation: string,
): MockCase {
  const caseId = `case-${String(n).padStart(4, "0")}`
  const finalHit = trace.find((hit) => hit.effect === outcome && hit.flag)
  return {
    case: {
      case_id: caseId,
      kind: "onboarding",
      status: "open",
      opened_at: new Date(Date.now() - minutesAgo * 60_000).toISOString(),
      applicant_id: `applicant-${String(n).padStart(4, "0")}`,
      assigned_to: null,
    },
    maskedId: `•••••••••${String(100 + n * 37).slice(-3)}`,
    results: results(overrides),
    decision: {
      case_id: caseId,
      outcome,
      label:
        finalHit?.flag !== null && finalHit?.flag !== undefined
          ? DECISION_LABEL[finalHit.flag]
          : "Tất cả kiểm tra đều đạt",
      decided_by: "policy",
      rule_trace: trace,
      // as policy/engine.py orders them: RED hits first, one flag per reason
      flags: [
        ...new Set(
          [
            ...trace.filter((h) => h.effect === "RED"),
            ...trace.filter((h) => h.effect !== "RED"),
          ].flatMap((h) => (h.flag ? [h.flag] : [])),
        ),
      ],
      policy_version: POLICY_VERSION,
    },
    explanation,
  }
}

export const MOCK_CASES: MockCase[] = [
  mockCase(
    1,
    12,
    "AMBER",
    [
      {
        rule: "R3",
        inputs: { face_match: 0.58, status: "grey" },
        effect: "AMBER",
        flag: "FACE_MISMATCH",
      },
    ],
    {
      face_match: {
        score: 0.58,
        status: "grey",
        reasons: ["FACE_SCORE_IN_GREY_ZONE"],
      },
    },
    "The face match score (0.58) is inside the confidence-warning band 0.55–0.65 around the threshold 0.60, so the policy sent the case to review (R3). The other nine checks have status pass.",
  ),
  mockCase(
    2,
    47,
    "RED",
    [
      {
        rule: "R1",
        inputs: { blacklist: 0.93, status: "hard_fail" },
        effect: "RED",
        flag: "BLACKLISTED",
      },
    ],
    {
      blacklist: {
        score: 0.93,
        status: "hard_fail",
        reasons: ["BLACKLIST_FUZZY_MATCH"],
        evidence: { matched_row: "bl-0042" },
      },
    },
    "The blacklist check returned a fuzzy match score of 0.93 against row bl-0042, above the threshold 0.85. A hard fail sends the case to review as RED (R1). The reviewer should compare the matched row with the OCR fields.",
  ),
  mockCase(
    3,
    95,
    "AMBER",
    [
      {
        rule: "R2b",
        inputs: { deepfake: 0.57, status: "grey" },
        effect: "AMBER",
        flag: "DEEPFAKE_SUSPECTED",
      },
    ],
    {
      deepfake: {
        score: 0.57,
        status: "grey",
        reasons: ["DEEPFAKE_SCORE_IN_GREY_ZONE"],
      },
    },
    "The deepfake score (0.57) is inside the confidence-warning band 0.40–0.60. Deepfake is report-only, so it can send a case to review as AMBER but never RED on its own (R2b).",
  ),
  mockCase(
    4,
    180,
    "RED",
    [
      {
        rule: "R1",
        inputs: { forgery: 0.81, status: "hard_fail" },
        effect: "RED",
        flag: "FORGED_DOCUMENT",
      },
      {
        rule: "R4",
        inputs: { attempt_pattern: 0.72, status: "fail" },
        effect: "AMBER",
        flag: "SUSPICIOUS_ATTEMPTS",
      },
    ],
    {
      forgery: {
        score: 0.81,
        status: "hard_fail",
        reasons: ["RECAPTURE_SUSPECTED"],
      },
      attempt_pattern: {
        score: 0.72,
        status: "fail",
        reasons: ["MANY_ATTEMPTS_SAME_ID_24H"],
      },
    },
    "The forgery / recapture score (0.81) is above the hard threshold, and the attempt-pattern check flagged repeated attempts with the same ID number in 24 hours. R1 makes the case RED; R4 adds a flag.",
  ),
]

export function findMockCase(caseId: string): MockCase | undefined {
  return MOCK_CASES.find((c) => c.case.case_id === caseId)
}
