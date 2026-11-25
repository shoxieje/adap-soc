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
  | "checking" // sent; the checks worker is running the checks and the policy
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
  /** VND; the mock's only: the IBM AML data has no balances. */
  balance?: number
  status: "active" | "locked"
  opened_at: string
}

export interface Transaction {
  id: string
  at: string
  from: string | null // account id; null = another bank
  to: string | null
  amount: number // VND unless `currency` says otherwise
  /** ISO code when not VND (the IBM AML data is in many currencies). */
  currency?: string
  channel: "transfer" | "qr" | "card" | "deposit" | "withdrawal"
  note: string
}

/** A transaction as its owner sees it. */
export interface MyTransaction extends Transaction {
  /** "self": the account paid itself, as IBM AML books a currency change. */
  direction: "in" | "out" | "self"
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
  threshold: number | null // AML: the alert's own C1 threshold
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
  trace: Span[]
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
  /** What the accounts paid in the alert paid on, up to six hours after it (the second step). */
  onward: Transaction[]
  note: string // AI-written, non-binding
  trace: Span[]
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
  /** The mock's only, as on `Account`. */
  balance?: number
  email?: string | null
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

// ------------------------------------------------------------------ what the machine did

/**
 * One step of a run, as an OpenTelemetry span: a name such as `check.face_match`, `policy`,
 * `agent.explainer`, `tool.read_checks` or `llm.generate`, its parent, and when it started and
 * how long it took, in ms from the start of the run. `attrs` are the span's attributes, already
 * safe to show (no prompt or image content).
 */
export interface Span {
  id: string
  parent: string | null
  name: string
  start_ms: number
  dur_ms: number
  status: "ok" | "flag" | "error" | "running"
  attrs: Record<string, string | number>
}

/** Where someone onboarding is right now. */
export type LiveStep = "card_front" | "card_back" | "face" | "checking" | "done"

export interface LiveCheck {
  check: string
  state: "waiting" | "running" | "done"
  result: CheckResult | null
}

/**
 * One onboarding in progress or just finished, for the live page. The real API will push these
 * as Server-Sent Events from `GET /api/v1/review/live` (one `session` event per change); until
 * then the page asks for the list every half second.
 */
export interface LiveSession {
  id: string
  name: string
  step: LiveStep
  status: ApplicationStatus
  started_at: string
  updated_at: string
  /** The three captures, each null until it is taken. */
  images: CaseImage[]
  checks: LiveCheck[]
  outcome: Outcome | null
  trace: Span[]
}
