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
  label: string // short deterministic reason for the colour, from the policy
  decided_by: "policy" | "reviewer"
  rule_trace: RuleHit[]
  flags: Flag[]
  policy_version: string
  trace_id?: string | null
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
  trace_id?: string | null
  /** This alert's investigation inside `trace_id` when that is its replayed day's trace. */
  trace_root?: string | null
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

export type SpanStatus = "ok" | "flag" | "error"
export type SpanKind = "llm" | "tool" | "check" | "step"

/**
 * One step of a run, as an OpenTelemetry span: a name such as `check.run`, `planner.step`,
 * `tool.call` or `llm.call`, its parent, and when it started and how long it took, in ms from
 * the start of the run. `attrs` are the span's attributes, already safe to show (no prompt or
 * image content).
 */
export interface Span {
  id: string
  parent: string | null
  name: string
  kind?: SpanKind
  start_ms: number
  dur_ms: number
  status: SpanStatus
  attrs: Record<string, string | number>
  /** An LLM call's model and usage; absent on every other step. */
  model?: string | null
  tokens_in?: number
  tokens_out?: number
  cost_usd?: number | null
}

/** Live page only: a span that is still in flight has status `"running"`. */
export type LiveSpan = Omit<Span, "status"> & {
  status: SpanStatus | "running"
}

// ------------------------------------------------------------------ traces (our own store)

/** A filter's values with how many rows have each, as the API counts them. */
export type Facets = Record<string, { value: string; count: number }[]>

export interface Paged<T> {
  items: T[]
  total: number
  facets?: Facets
}

/** One run the system made: an onboarding run or a day's AML replay. */
export interface TraceRow {
  trace_id: string
  name: string // "onboarding.run" | "replay.day" | ...
  subject_id: string | null // the case id or replay day ("YYYY-MM-DD"); null when none
  user_id: string | null
  user_name: string | null
  started_at: string
  duration_ms: number
  llm_ms?: number
  tool_ms?: number
  outcome: string | null // "GREEN" | "AMBER" | "RED" | "error" | ...
  spans: number
  tokens_in: number
  tokens_out: number
  cost_usd: number | null // the priced calls' sum
  /** LLM calls on a model with no price: not in cost_usd. */
  unpriced?: number
}

export interface TraceDetail {
  trace: TraceRow
  spans: Span[]
}

export interface TraceQuery {
  q?: string
  name?: string[]
  outcome?: string[]
  user_id?: string
  sort?: "started_at" | "duration_ms" | "cost_usd" | "tokens"
  dir?: "asc" | "desc"
  offset?: number
  limit?: number
}

/** Per person: how many runs and what they cost. */
export interface TraceUser {
  user_id: string
  user_name: string | null
  first_at: string
  last_at: string
  traces: number
  tokens: number
  cost_usd: number | null
  unpriced?: number
}

export interface Overview {
  traces: number
  spans: number
  tokens: number
  cost_usd: number | null
  unpriced?: number
  latency: {
    p50_ms: number
    p95_ms: number
    llm_share: number
    tool_share: number
  }
  by_day: { day: string; traces: number; cost_usd: number | null }[]
  by_model: {
    model: string
    calls: number
    tokens: number
    cost_usd: number | null
  }[]
  by_name: {
    name: string
    traces: number
    p95_ms: number
    cost_usd: number | null
  }[]
  outcomes: { outcome: string; count: number }[]
  top_users: {
    user_id: string
    user_name: string | null
    cost_usd: number | null
  }[]
}

/** GET /aml/network: the open alerts as clusters of accounts that trade together. */
export interface NetworkNode {
  id: string
  holder: string
  role: "alert" | "counterparty"
  score: number | null
}
export interface NetworkEdge {
  source: string
  target: string
  amount_usd: number
  count: number
}
export interface Cluster {
  id: string
  score: number | null
  amount_usd: number
  alerts: {
    case_id: string
    account_id: string
    score: number | null
    threshold: number | null
    opened_at: string
    trace_id: string | null
  }[]
  nodes: NetworkNode[]
  edges: NetworkEdge[]
  reasons: { code: string; label: string; count: number }[]
}
export interface AmlNetwork {
  alerts: number
  clusters: Cluster[]
}

/** POST /api/v1/chat & POST /api/v1/feedback (chatbot/chat_api_contract.json). */
export type ChatStatus = "ok" | "empty" | "refused" | "error"
export type ChatFeedbackRating = "up" | "down"

export interface ChatTableColumn {
  key: string
  label: string
  align?: "left" | "right"
}

export interface ChatStructuredTable {
  title: string
  columns: ChatTableColumn[]
  rows: Record<string, string | number | boolean | null>[]
}

export interface ChatCitation {
  source_type:
    | "db_analytics"
    | "aml_rule"
    | "banking_glossary"
    | "legal_document"
  source_id: string
  label: string
  reference: string
}

export interface ChatToolCall {
  name: string
  status: "ok" | "empty" | "not_found" | "error"
  latency_ms: number
}

export interface ChatRequest {
  session_id: string
  query: string
}

export interface ChatResponse {
  message_id: string
  status: ChatStatus
  answer_markdown: string
  structured_table: ChatStructuredTable | null
  citations: ChatCitation[]
  tools_called: ChatToolCall[]
  latency_ms: number
}

export interface ChatFeedbackRequest {
  message_id: string
  rating: ChatFeedbackRating
  comment?: string | null
}

export interface ChatFeedbackResponse {
  saved: boolean
  message_id: string
}
