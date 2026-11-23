// Contracts for the endpoints the backend does not serve yet (onboarding result, the customer's
// account, the review queue, AML). They mirror backend/ekyc/contracts where one exists
// (check.py, decision.py, case.py). When a route lands, regenerate src/client and replace the
// matching function in api/ekyc.ts with the generated service: the pages do not change.

export type Outcome = "GREEN" | "AMBER" | "RED"
export type CheckStatus = "pass" | "grey" | "fail" | "hard_fail" | "error"
export type Direction = "higher_is_safer" | "higher_is_riskier"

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

export interface CheckResult {
  check: string
  score: number | null
  direction: Direction
  threshold: number | null
  grey_zone: [number, number] | null
  status: CheckStatus
  reasons: string[]
}

export interface RuleHit {
  rule: string
  inputs: Record<string, number | string | boolean | null>
  effect: Outcome | "request_retake" | "alert"
  flag: Flag | null
}

export interface Decision {
  outcome: Outcome
  decided_by: "policy" | "reviewer"
  rule_trace: RuleHit[]
  flags: Flag[]
  policy_version: string
}

/** One field read from the card (FR-4). `value` is what the applicant confirmed. */
export interface CardField {
  key:
    | "id_number"
    | "full_name"
    | "date_of_birth"
    | "sex"
    | "home"
    | "address"
    | "expiry"
  label: string
  read: string
  value: string
}

export type ApplicationStatus =
  | "collecting" // captures still coming in
  | "in_review" // AMBER / RED: a reviewer decides
  | "verified"
  | "rejected"

export type ReviewAction = "approve" | "reject" | "request_documents"

export interface ReviewerDecision {
  action: ReviewAction
  reason: string | null
  by: string
  at: string
}

/** The applicant's own view: never scores, thresholds or failed check names (FR-6, S-9). */
export interface MyApplication {
  id: string
  status: ApplicationStatus
  captured: { front: boolean; back: boolean; selfie: boolean }
  fields: CardField[] | null
  submitted_at: string | null
  /** Plain words for the applicant when rejected or asked for documents; generic on purpose. */
  message: string | null
}

export interface Account {
  id: string
  number: string
  holder: string
  balance: number // VND
  status: "active" | "locked"
  opened_at: string
}

export interface Transaction {
  id: string
  at: string
  from: string | null // account id; null = another bank
  to: string | null
  amount: number // VND
  channel: "transfer" | "qr" | "card" | "deposit" | "withdrawal"
  note: string
}

/** A transaction as its owner sees it. */
export interface MyTransaction extends Transaction {
  direction: "in" | "out"
  counterparty: string
}

// ------------------------------------------------------------------ staff

export interface QueueItem {
  kind: "kyc" | "aml"
  id: string
  title: string
  subtitle: string
  outcome: Outcome | null // KYC
  score: number | null // AML
  opened_at: string
  status: "open" | "decided"
}

export interface CaseImage {
  label: string
  src: string | null // data URL in the mock, a signed URL from the API later
}

export interface ReviewCase {
  id: string
  applicant: { id: string; full_name: string; email: string; masked_id: string }
  status: ApplicationStatus
  opened_at: string
  images: CaseImage[]
  fields: CardField[]
  results: CheckResult[]
  decision: Decision
  explanation: string // AI-written, non-binding (FR-11)
  reviewer_decision: ReviewerDecision | null
}

export type AlertAction = "dismiss" | "watch" | "lock"

export interface AlertRule {
  code: string
  label: string
  detail: string
}

export interface ShapItem {
  feature: string
  label: string
  value: number // contribution to the score, signed
}

export interface AmlAlert {
  id: string
  account: AccountSummary
  score: number
  threshold: number
  opened_at: string
  window: { from: string; to: string }
  rules: AlertRule[]
  shap: ShapItem[]
  transactions: Transaction[]
  note: string // AI-written, non-binding
  status: "open" | "decided"
  decision: {
    action: AlertAction
    note: string | null
    by: string
    at: string
  } | null
}

export interface AccountSummary {
  id: string
  number: string
  holder: string
  balance: number
  status: "active" | "locked"
  opened_at: string
  max_score: number | null
  open_alerts: number
  txn_count: number
}

export interface Page<T> {
  items: T[]
  total: number
}

export interface LogEntry {
  id: string
  at: string
  actor:
    | "policy"
    | "model"
    | "rule"
    | "agent"
    | "reviewer"
    | "applicant"
    | "system"
  text: string
  ref: { kind: "kyc" | "aml" | "account"; id: string } | null
}

export interface ModelInfo {
  name: string
  version: string
  threshold: number
  pr_auc: number
  recall: number
  false_alarm_rate: number
}
