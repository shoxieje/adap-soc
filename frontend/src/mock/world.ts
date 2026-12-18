// MOCK DATA, synthetic only: no real names, ID numbers or faces (AGENTS.md).
// The whole mock backend in one place: the state, its persistence, the onboarding policy
// stand-in and a small transaction world with the four AML rules, a score and alerts.
// Numbers are illustrative except the model card (AML-1 r02, eval/results/report.md).

import type {
  AlertRule,
  CardField,
  CheckResult,
  Decision,
  Flag,
  LogEntry,
  Outcome,
  ReviewerDecision,
  RuleHit,
  ShapItem,
  Transaction,
} from "@/api/types"
import type { InvestigationNote } from "@/client"
import { FLAG_LABEL } from "@/components/Staff/labels"
import { intlLocale, t, tx } from "@/lib/i18n"
import { kycTrace, traceEnd } from "./trace"

// ------------------------------------------------------------------ state

export interface MockUser {
  id: string
  email: string
  full_name: string
  role: "applicant" | "reviewer"
  created_at: string
}

export interface MockApp {
  id: string
  user_id: string
  status: "collecting" | "checking" | "in_review" | "verified" | "rejected"
  opened_at: number
  /** Wall-clock ms the checks started; the run plays out over its trace from here. */
  checks_from?: number
  submitted_at: number | null
  images: { front?: string; back?: string; selfie?: string } // image keys
  id_number: string
  fields: CardField[] | null
  results: CheckResult[]
  decision: Decision | null
  explanation: string
  reviewer: ReviewerDecision | null
  message: string | null
}

export interface MockAccount {
  id: string
  user_id: string | null
  number: string
  holder: string
  balance: number
  status: "active" | "locked"
  opened_at: number
  pattern: Pattern | null // set on accounts the world makes launder; never shown to staff
  max_score: number | null
}

export interface MockTxn extends Omit<Transaction, "at"> {
  at: number
}

export interface MockAlert {
  id: string
  account: string
  score: number
  opened_at: number
  from: number
  to: number
  rules: Omit<AlertRule, "legal_refs">[]
  shap: Omit<ShapItem, "code">[]
  txns: string[]
  note: InvestigationNote
  status: "open" | "decided"
  decision: {
    action: "dismiss" | "watch" | "lock"
    note: string | null
    by: string
    at: number
  } | null
}

export interface MockLog extends Omit<LogEntry, "at"> {
  at: number
}

type Pattern = "fan_in" | "fan_out" | "burst" | "pass_through"
type Pending = Omit<MockTxn, "id">

export interface MockState {
  v: 5
  clock: number
  lastEval: number
  users: MockUser[]
  apps: MockApp[]
  accounts: MockAccount[]
  txns: MockTxn[]
  pending: Pending[]
  alerts: MockAlert[]
  log: MockLog[]
  sessions: Record<string, string> // liveness nonce -> user id
  seq: number
}

const KEY = "ekyc-mock-state"
const IMG = "ekyc-mock-img:"
const HOUR = 3_600_000
const MIN = 60_000
export const THRESHOLD = 0.583
export const POLICY_VERSION = "v1-draft+mock"

let state: MockState | null = null
const listeners = new Set<() => void>()

export function onChange(fn: () => void) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

function load(): MockState | null {
  try {
    const raw = localStorage.getItem(KEY)
    const s = raw ? (JSON.parse(raw) as MockState) : null
    if (s?.v !== 5) return null
    // A world saved after "+24 giờ" may be ahead of now: bring it back.
    if (s.clock > Date.now()) shift(s, Date.now() - s.clock)
    return s
  } catch {
    return null
  }
}

function save(s: MockState) {
  try {
    localStorage.setItem(KEY, JSON.stringify(s))
  } catch {
    // storage full or blocked: the mock keeps working in memory
  }
}

export function world(): MockState {
  if (!state) {
    state = load()
    if (!state) {
      // Saved at once, so a reload or a second tab sees the same people and money.
      state = seed()
      save(state)
    }
  }
  return state
}

/** Every write goes through here: re-read (another tab may have written), change, save. */
export function mutate<T>(fn: (s: MockState) => T): T {
  state = load() ?? world()
  const out = fn(state)
  save(state)
  for (const l of listeners) l()
  return out
}

// Another tab wrote: drop the cached copy so the next read sees it.
window.addEventListener("storage", (e) => {
  if (e.key === KEY) {
    state = load()
    for (const l of listeners) l()
  }
})

export function putImage(key: string, dataUrl: string) {
  try {
    localStorage.setItem(IMG + key, dataUrl)
  } catch {
    // too big for storage: the reviewer sees the placeholder
  }
}
export const getImage = (key?: string) =>
  key ? localStorage.getItem(IMG + key) : null

// ------------------------------------------------------------------ helpers

const R = Math.random
const ri = (a: number, b: number) => a + Math.floor(R() * (b - a + 1))
const pick = <T>(a: readonly T[]) => a[Math.floor(R() * a.length)]
const shuffle = <T>(a: T[]) => {
  const b = a.slice()
  for (let i = b.length - 1; i > 0; i--) {
    const j = Math.floor(R() * (i + 1))
    ;[b[i], b[j]] = [b[j], b[i]]
  }
  return b
}
const gauss = () => {
  let u = 0
  let v = 0
  while (!u) u = R()
  while (!v) v = R()
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v)
}
export const nextId = (s: MockState, prefix: string, width = 4) =>
  `${prefix}${String(++s.seq).padStart(width, "0")}`
const vndShort = (n: number) => {
  const loc = intlLocale()
  return n >= 1e9
    ? `${(n / 1e9).toLocaleString(loc, { maximumFractionDigits: 1 })} ${tx("B", "tỷ")}`
    : n >= 1e6
      ? `${(n / 1e6).toLocaleString(loc, { maximumFractionDigits: 1 })} ${tx("M", "triệu")}`
      : `${Math.round(n / 1e3).toLocaleString(loc)} ${tx("K", "nghìn")}`
}
export function log(
  s: MockState,
  actor: LogEntry["actor"],
  text: string,
  ref: LogEntry["ref"] = null,
  at = s.clock,
) {
  s.log.push({ id: nextId(s, "L", 6), at, actor, text, ref })
  if (s.log.length > 600) s.log.splice(0, s.log.length - 600)
}

/** The clock moves at least as fast as real time, and never backwards. */
export function tick(s: MockState) {
  s.clock = Math.max(s.clock + MIN, Date.now())
  return s.clock
}

// ------------------------------------------------------------------ synthetic people

const HO = [
  "Nguyễn",
  "Trần",
  "Lê",
  "Phạm",
  "Hoàng",
  "Phan",
  "Vũ",
  "Võ",
  "Đặng",
  "Bùi",
  "Đỗ",
  "Hồ",
  "Ngô",
  "Dương",
  "Lý",
]
const DEM = [
  "Văn",
  "Thị",
  "Minh",
  "Ngọc",
  "Thu",
  "Đức",
  "Thanh",
  "Quốc",
  "Bảo",
  "Hữu",
  "Khánh",
  "Gia",
]
const TEN = [
  "An",
  "Bình",
  "Châu",
  "Dũng",
  "Giang",
  "Hà",
  "Hải",
  "Hạnh",
  "Hiếu",
  "Huy",
  "Hương",
  "Khang",
  "Khoa",
  "Lan",
  "Linh",
  "Long",
  "Mai",
  "My",
  "Nam",
  "Ngân",
  "Phúc",
  "Quân",
  "Quỳnh",
  "Sơn",
  "Tâm",
  "Thảo",
  "Trang",
  "Trung",
  "Tuấn",
  "Vy",
  "Yến",
]
const PLACES = [
  "Hà Nội",
  "Hải Phòng",
  "Nam Định",
  "Thanh Hoá",
  "Nghệ An",
  "Huế",
  "Đà Nẵng",
  "Bình Định",
  "Khánh Hoà",
  "Lâm Đồng",
  "TP. Hồ Chí Minh",
  "Cần Thơ",
]

export const randomName = () => `${pick(HO)} ${pick(DEM)} ${pick(TEN)}`
// Synthetic numbers start 000 0..: no province code, so never a real CCCD.
const randomIdNumber = () =>
  `0000${ri(9, 9)}${String(ri(0, 9_999_999)).padStart(7, "0")}`
const accountNumber = () =>
  `${ri(1, 9)}${String(ri(0, 999_999_999)).padStart(9, "0")}`
export const maskId = (id: string) => `•••••••••${id.slice(-3)}`

function readFields(fullName: string, idNumber: string): CardField[] {
  const year = ri(1970, 2004)
  const f = (key: CardField["key"], label: string, v: string): CardField => ({
    key,
    label,
    read: v,
    value: v,
  })
  return [
    f("id_number", tx("ID number", "Số CCCD"), idNumber),
    f("full_name", tx("Full name", "Họ và tên"), fullName.toUpperCase()),
    f(
      "date_of_birth",
      tx("Date of birth", "Ngày sinh"),
      `${String(ri(1, 28)).padStart(2, "0")}/${String(ri(1, 12)).padStart(2, "0")}/${year}`,
    ),
    f(
      "sex",
      tx("Sex", "Giới tính"),
      R() < 0.5 ? tx("Male", "Nam") : tx("Female", "Nữ"),
    ),
    f("home", tx("Place of origin", "Quê quán"), pick(PLACES)),
    f(
      "address",
      tx("Permanent address", "Nơi thường trú"),
      tx(
        `${ri(1, 200)} Sample Street, ${pick(PLACES)}`,
        `${ri(1, 200)} đường Mẫu, ${pick(PLACES)}`,
      ),
    ),
    f(
      "expiry",
      tx("Expiry date", "Có giá trị đến"),
      `01/01/${2031 + ri(0, 14)}`,
    ),
  ]
}

// ------------------------------------------------------------------ onboarding policy (stand-in)

export const CHECKS: { name: string; label: string }[] = [
  {
    name: "capture_quality",
    get label() {
      return tx("Image sharpness", "Khung hình đủ rõ")
    },
  },
  {
    name: "document_type",
    get label() {
      return tx("Document type & side", "Đúng loại và mặt giấy tờ")
    },
  },
  {
    name: "quality_gate",
    get label() {
      return tx("Document quality", "Giấy tờ đạt chất lượng")
    },
  },
  {
    name: "ocr",
    get label() {
      return tx("Card text reading", "Đọc chữ trên thẻ (OCR)")
    },
  },
  {
    name: "cccd_rules",
    get label() {
      return tx("ID number rules", "Quy tắc số CCCD")
    },
  },
  {
    name: "forgery",
    get label() {
      return tx("Document forgery", "Giả mạo giấy tờ")
    },
  },
  {
    name: "blacklist",
    get label() {
      return tx("Watchlist", "Danh sách đen")
    },
  },
  {
    name: "face_match",
    get label() {
      return tx("Face match", "Khớp khuôn mặt")
    },
  },
  {
    name: "liveness",
    get label() {
      return tx("Live person check", "Người thật")
    },
  },
  {
    name: "deepfake",
    get label() {
      return tx("Altered video check", "Video giả (deepfake)")
    },
  },
  {
    name: "duplicate_face",
    get label() {
      return tx("Face on another application", "Khuôn mặt trùng hồ sơ khác")
    },
  },
  {
    name: "attempt_pattern",
    get label() {
      return tx("Unusual retry pattern", "Số lần thử bất thường")
    },
  },
]

const PASSING: Record<
  string,
  Omit<CheckResult, "check" | "status" | "reasons">
> = {
  capture_quality: {
    score: 1,
    direction: "higher_is_safer",
    threshold: 0.5,
    grey_zone: null,
  },
  document_type: {
    score: 0.99,
    direction: "higher_is_safer",
    threshold: 0.902,
    grey_zone: null,
  },
  quality_gate: {
    score: 0.91,
    direction: "higher_is_safer",
    threshold: 0.5,
    grey_zone: null,
  },
  ocr: {
    score: 0.94,
    direction: "higher_is_safer",
    threshold: 0.8,
    grey_zone: [0.75, 0.85],
  },
  cccd_rules: {
    score: null,
    direction: "higher_is_safer",
    threshold: null,
    grey_zone: null,
  },
  forgery: {
    score: 0.08,
    direction: "higher_is_riskier",
    threshold: 0.5,
    grey_zone: [0.4, 0.6],
  },
  blacklist: {
    score: 0.12,
    direction: "higher_is_riskier",
    threshold: 0.85,
    grey_zone: [0.75, 0.9],
  },
  face_match: {
    score: 0.82,
    direction: "higher_is_safer",
    threshold: 0.6,
    grey_zone: [0.55, 0.65],
  },
  liveness: {
    score: 0.95,
    direction: "higher_is_safer",
    threshold: 0.7,
    grey_zone: [0.65, 0.75],
  },
  deepfake: {
    score: 0.05,
    direction: "higher_is_riskier",
    threshold: 0.5,
    grey_zone: [0.4, 0.6],
  },
  duplicate_face: {
    score: 0.21,
    direction: "higher_is_riskier",
    threshold: 0.7,
    grey_zone: [0.65, 0.75],
  },
  attempt_pattern: {
    score: 0.1,
    direction: "higher_is_riskier",
    threshold: 0.6,
    grey_zone: null,
  },
}

interface Scenario {
  outcome: Outcome
  check: string
  score: number
  status: CheckResult["status"]
  reason: string
  rule: string
  flag: Flag
  explanation: string
}

function getScenarios(): Scenario[] {
  return [
    {
      outcome: "AMBER",
      check: "face_match",
      score: 0.58,
      status: "grey",
      reason: "FACE_SCORE_IN_GREY_ZONE",
      rule: "R3",
      flag: "FACE_MISMATCH",
      explanation: tx(
        "Face match scored 0.58, close to the 0.60 threshold, so automatic approval did not trigger. The other nine checks passed. Compare the selfie with the ID photo visually.",
        "Khuôn mặt khớp 0,58, sát ngưỡng 0,60 nên máy không tự quyết được. Chín kiểm tra còn lại đều đạt. Hãy so ảnh khuôn mặt với ảnh trên thẻ bằng mắt.",
      ),
    },
    {
      outcome: "AMBER",
      check: "deepfake",
      score: 0.57,
      status: "grey",
      reason: "DEEPFAKE_SCORE_IN_GREY_ZONE",
      rule: "R2b",
      flag: "DEEPFAKE_SUSPECTED",
      explanation: tx(
        "Altered video risk scored 0.57, close to the 0.50 threshold. All other checks passed. Review the face recording before approving.",
        "Điểm video giả là 0,57, sát ngưỡng 0,50. Các kiểm tra khác đều đạt. Hãy xem lại video khuôn mặt trước khi duyệt.",
      ),
    },
    {
      outcome: "RED",
      check: "forgery",
      score: 0.92,
      status: "hard_fail",
      reason: "RECAPTURE_SUSPECTED",
      rule: "R1",
      flag: "FORGED_DOCUMENT",
      explanation: tx(
        "The front of the ID shows signs of being photographed from a screen or printout (score 0.92, threshold 0.50). Face checks passed, so the issue is with the document.",
        "Mặt trước thẻ có dấu hiệu chụp lại từ màn hình hoặc bản in (điểm 0,92, ngưỡng 0,50). Khuôn mặt đều đạt, nên vấn đề nằm ở giấy tờ.",
      ),
    },
    {
      outcome: "RED",
      check: "duplicate_face",
      score: 0.91,
      status: "hard_fail",
      reason: "FACE_ON_OTHER_ID",
      rule: "R1",
      flag: "DUPLICATE_IDENTITY",
      explanation: tx(
        "This face matches another application under a different ID number (score 0.91). One person may be using multiple IDs. Open the other case to compare.",
        "Khuôn mặt này khớp 0,91 với một hồ sơ khác mở bằng số CCCD khác. Có thể một người dùng nhiều giấy tờ. Hãy mở hồ sơ kia để so.",
      ),
    },
  ]
}

function runPolicy(
  forced?: Outcome,
  check?: string,
): Pick<MockApp, "results" | "decision" | "explanation"> {
  const scenarios = getScenarios()
  const outcome: Outcome =
    forced ?? (R() < 0.55 ? "GREEN" : R() < 0.65 ? "AMBER" : "RED")
  const sc =
    outcome === "GREEN"
      ? null
      : (scenarios.find((x) => x.outcome === outcome && x.check === check) ??
        pick(scenarios.filter((x) => x.outcome === outcome)))
  const results: CheckResult[] = CHECKS.map(({ name }) => ({
    check: name,
    ...PASSING[name],
    status: "pass",
    reasons: [],
    ...(sc && sc.check === name
      ? { score: sc.score, status: sc.status, reasons: [sc.reason] }
      : {}),
  }))
  const trace: RuleHit[] = sc
    ? [
        {
          rule: sc.rule,
          inputs: { [sc.check]: sc.score, status: sc.status },
          effect: sc.outcome,
          flag: sc.flag,
        },
      ]
    : []
  return {
    results,
    decision: {
      outcome,
      label: sc
        ? FLAG_LABEL[sc.flag]
        : tx("All checks passed", "Tất cả kiểm tra đều đạt"),
      decided_by: "policy",
      rule_trace: trace,
      flags: sc ? [sc.flag] : [],
      policy_version: POLICY_VERSION,
    },
    explanation: sc
      ? sc.explanation
      : tx(
          "All ten checks passed. Policy approved the application automatically (GREEN).",
          "Mười bước kiểm tra đều đạt. Chính sách tự duyệt hồ sơ (GREEN).",
        ),
  }
}

export function appFor(s: MockState, userId: string) {
  const mine = s.apps.filter((a) => a.user_id === userId)
  return mine[mine.length - 1] ?? null
}

export function startApp(s: MockState, user: MockUser): MockApp {
  const app: MockApp = {
    id: nextId(s, "KYC-"),
    user_id: user.id,
    status: "collecting",
    opened_at: tick(s),
    submitted_at: null,
    images: {},
    id_number: randomIdNumber(),
    fields: null,
    results: [],
    decision: null,
    explanation: "",
    reviewer: null,
    message: null,
  }
  s.apps.push(app)
  return app
}

export function captured(s: MockState, app: MockApp) {
  if (app.images.front && app.images.back && !app.fields) {
    const name =
      s.users.find((u) => u.id === app.user_id)?.full_name || randomName()
    app.fields = readFields(name, app.id_number)
  }
}

/** The trace of an application's checks, the same on every read. */
export function appTrace(app: MockApp) {
  if (!app.decision) return []
  return kycTrace(
    app.id,
    app.results,
    app.decision.outcome,
    app.decision.rule_trace[0]?.rule ?? null,
  )
}

/** The prepared applicants a presenter can pick instead of using the camera. */
export const SAMPLES: {
  id: string
  label: string
  hint: string
  outcome: Outcome
  check?: string
}[] = [
  {
    id: "ok",
    get label() {
      return tx("Valid application", "Hồ sơ hợp lệ")
    },
    get hint() {
      return tx("All checks pass", "Mọi kiểm tra đều đạt")
    },
    outcome: "GREEN",
  },
  {
    id: "face",
    get label() {
      return tx(
        "Face slightly differs from ID photo",
        "Khuôn mặt hơi khác ảnh thẻ",
      )
    },
    get hint() {
      return tx("Routed to manual review", "Cần người duyệt xem lại")
    },
    outcome: "AMBER",
    check: "face_match",
  },
  {
    id: "forged",
    get label() {
      return tx("Tampered ID card", "Thẻ bị sửa thông tin")
    },
    get hint() {
      return tx("Blocked for document forgery", "Bị chặn vì giấy tờ giả")
    },
    outcome: "RED",
    check: "forgery",
  },
  {
    id: "duplicate",
    get label() {
      return tx(
        "Face already on another application",
        "Khuôn mặt đã có ở hồ sơ khác",
      )
    },
    get hint() {
      return tx("Blocked for duplicate identity", "Bị chặn vì trùng danh tính")
    },
    outcome: "RED",
    check: "duplicate_face",
  },
]

/** Sent: the checks worker takes over. The result lands when its run ends (settle). */
export function submit(
  s: MockState,
  app: MockApp,
  sample?: (typeof SAMPLES)[number],
) {
  Object.assign(
    app,
    sample ? runPolicy(sample.outcome, sample.check) : runPolicy(),
  )
  app.submitted_at = tick(s)
  app.status = "checking"
  app.checks_from = Date.now()
}

/** Every run whose trace has ended gets its outcome: an account, or a case for a reviewer. */
export function settle(s: MockState) {
  for (const app of s.apps) {
    if (app.status !== "checking") continue
    if (Date.now() < (app.checks_from ?? 0) + traceEnd(appTrace(app))) continue
    finish(s, app)
  }
}

export const settleDue = (s: MockState) =>
  s.apps.some(
    (a) =>
      a.status === "checking" &&
      Date.now() >= (a.checks_from ?? 0) + traceEnd(appTrace(a)),
  )

function finish(s: MockState, app: MockApp) {
  const user = s.users.find((u) => u.id === app.user_id)
  const outcome = app.decision?.outcome
  log(
    s,
    "policy",
    tx(
      `Application ${app.id} (${user?.full_name}): ${outcome}${app.decision?.flags.length ? `, ${app.decision.flags.join(", ")}` : ""}.`,
      `Hồ sơ ${app.id} (${user?.full_name}): ${outcome}${app.decision?.flags.length ? `, ${app.decision.flags.join(", ")}` : ""}.`,
    ),
    { kind: "kyc", id: app.id },
  )
  if (outcome === "GREEN") {
    app.status = "verified"
    openAccount(s, app)
  } else {
    app.status = "in_review"
    log(
      s,
      "agent",
      tx(
        `Summary note drafted for ${app.id}. Waiting for manual review.`,
        `Đã viết ghi chú cho ${app.id}. Chờ người duyệt.`,
      ),
      {
        kind: "kyc",
        id: app.id,
      },
    )
  }
}

function openAccount(s: MockState, app: MockApp) {
  const user = s.users.find((u) => u.id === app.user_id)
  if (!user || s.accounts.some((a) => a.user_id === user.id)) return
  const acc: MockAccount = {
    id: nextId(s, "A", 5),
    user_id: user.id,
    number: accountNumber(),
    holder: user.full_name,
    balance: 0,
    status: "active",
    opened_at: s.clock,
    pattern: null,
    max_score: null,
  }
  s.accounts.push(acc)
  pushTxn(s, {
    at: s.clock,
    from: null,
    to: acc.id,
    amount: 5_000_000,
    channel: "deposit",
    note: tx("Initial deposit", "Nạp tiền lần đầu"),
  })
  log(
    s,
    "system",
    tx(
      `Opened account ${acc.number} for ${user.full_name}.`,
      `Mở tài khoản ${acc.number} cho ${user.full_name}.`,
    ),
    {
      kind: "account",
      id: acc.id,
    },
  )
}

function rejectMessage(reason: string | null): string {
  const map: Record<string, string> = {
    "Ảnh không rõ": tx(
      "The document photo was not clear enough to read.",
      "Ảnh giấy tờ chưa đủ rõ để đọc thông tin.",
    ),
    "Blurry photo": tx(
      "The document photo was not clear enough to read.",
      "Ảnh giấy tờ chưa đủ rõ để đọc thông tin.",
    ),
    "Khuôn mặt không khớp": tx(
      "Your face did not match the photo on the ID card.",
      "Khuôn mặt chưa khớp với ảnh trên thẻ.",
    ),
    "Face mismatch": tx(
      "Your face did not match the photo on the ID card.",
      "Khuôn mặt chưa khớp với ảnh trên thẻ.",
    ),
  }
  return (
    (reason && map[reason]) ||
    tx(
      "This application did not meet the requirements to open an account.",
      "Hồ sơ chưa đáp ứng điều kiện mở tài khoản.",
    )
  )
}

export function decideApp(
  s: MockState,
  app: MockApp,
  action: ReviewerDecision["action"],
  reason: string | null,
  by: string,
) {
  app.reviewer = { action, reason, by, at: new Date(tick(s)).toISOString() }
  if (action === "approve") {
    app.status = "verified"
    app.message = null
    openAccount(s, app)
  } else if (action === "reject") {
    app.status = "rejected"
    // Generic on purpose: never say which risk check failed (FR-6, S-9).
    app.message = rejectMessage(reason)
  } else {
    app.status = "rejected"
    app.message = tx(
      "We need clearer document photos. Please retake them.",
      "Chúng tôi cần ảnh giấy tờ rõ hơn. Bạn hãy chụp lại.",
    )
  }
  const label = {
    approve: t("action.approve"),
    reject: t("action.reject"),
    request_documents: t("action.request_documents"),
  }[action]
  log(
    s,
    "reviewer",
    tx(
      `${label} application ${app.id}${reason ? `: ${reason}` : ""}.`,
      `${label} hồ sơ ${app.id}${reason ? `: ${reason}` : ""}.`,
    ),
    { kind: "kyc", id: app.id },
  )
}

// ------------------------------------------------------------------ transactions and AML

export function pushTxn(s: MockState, t: Pending) {
  const txn: MockTxn = {
    ...t,
    id: nextId(s, "GD", 6),
    amount: Math.round(t.amount),
  }
  s.txns.push(txn)
  const from = t.from ? s.accounts.find((a) => a.id === t.from) : null
  const to = t.to ? s.accounts.find((a) => a.id === t.to) : null
  if (from) from.balance = Math.max(0, from.balance - txn.amount)
  if (to) to.balance += txn.amount
  if (s.txns.length > 4000) s.txns.splice(0, s.txns.length - 4000)
  return txn
}

const NOTES_PAIRS: readonly (readonly [en: string, vi: string])[] = [
  ["lunch", "tiền ăn trưa"],
  ["rent payment", "trả tiền nhà"],
  ["family support", "gửi mẹ"],
  ["electricity bill", "tiền điện"],
  ["online shopping", "mua hàng online"],
  ["coffee", "cà phê"],
  ["class fund", "góp quỹ lớp"],
  ["repayment", "trả nợ"],
  ["tuition", "tiền học"],
  ["groceries", "đi chợ"],
  ["split dinner", "chia tiền ăn"],
  ["birthday gift", "quà sinh nhật"],
]
const randomNote = () => {
  const [en, vi] = pick(NOTES_PAIRS)
  return tx(en, vi)
}
const CHANNELS: Transaction["channel"][] = [
  "transfer",
  "transfer",
  "transfer",
  "qr",
  "qr",
  "card",
]
const HOUR_LOAD = [
  0.15, 0.1, 0.1, 0.1, 0.15, 0.3, 0.6, 0.9, 1.2, 1.3, 1.3, 1.4, 1.5, 1.3, 1.2,
  1.2, 1.3, 1.4, 1.5, 1.5, 1.4, 1.1, 0.8, 0.4,
]

function others(s: MockState, a: MockAccount, k: number) {
  return shuffle(
    s.accounts.filter((x) => x.id !== a.id && x.status === "active"),
  ).slice(0, k)
}

/** Schedules one laundering episode for `a` starting at `t0`. */
function plan(s: MockState, a: MockAccount, t0: number) {
  const P = s.pending
  const m = (n: number) => t0 + n * MIN
  if (a.pattern === "fan_in") {
    const src = others(s, a, ri(3, 6))
    let total = 0
    src.forEach((x, i) => {
      const amt = ri(9, 25) * 1e6 + ri(0, 9) * 1e5
      total += amt
      P.push({
        at: m(i * ri(3, 8)),
        from: x.id,
        to: a.id,
        amount: amt,
        channel: "transfer",
        note: "",
      })
    })
    const dst = others(s, a, 1)[0]
    P.push({
      at: m(42 + ri(0, 10)),
      from: a.id,
      to: dst?.id ?? null,
      amount: total * (0.92 + R() * 0.07),
      channel: "transfer",
      note: "",
    })
  } else if (a.pattern === "fan_out") {
    const big = ri(50, 150) * 1e6
    P.push({
      at: m(0),
      from: null,
      to: a.id,
      amount: big,
      channel: "deposit",
      note: "",
    })
    const dst = others(s, a, ri(5, 8))
    let left = big * (0.9 + R() * 0.08)
    dst.forEach((x, i) => {
      const amt =
        i === dst.length - 1
          ? left
          : Math.round(((left / (dst.length - i)) * (0.8 + R() * 0.4)) / 1e5) *
            1e5
      left -= amt
      P.push({
        at: m(6 + i * ri(3, 6)),
        from: a.id,
        to: x.id,
        amount: amt,
        channel: "transfer",
        note: "",
      })
    })
  } else if (a.pattern === "burst") {
    P.push({
      at: m(0),
      from: null,
      to: a.id,
      amount: 80e6,
      channel: "deposit",
      note: "",
    })
    const dst = others(s, a, ri(2, 4))
    const n = ri(10, 14)
    for (let i = 0; i < n; i++)
      P.push({
        at: m(3 + i * ri(2, 4)),
        from: a.id,
        to: pick(dst).id,
        amount: pick([5e6, 5e6, 10e6]),
        channel: "qr",
        note: "",
      })
  } else {
    const src = others(s, a, 1)[0]
    const amt = ri(30, 90) * 1e6
    P.push({
      at: m(0),
      from: src?.id ?? null,
      to: a.id,
      amount: amt,
      channel: src ? "transfer" : "deposit",
      note: "",
    })
    const dst = others(s, a, ri(1, 2))
    dst.forEach((x, i) => {
      P.push({
        at: m(12 + i * ri(5, 12)),
        from: a.id,
        to: x.id,
        amount: (amt * (0.92 + R() * 0.13)) / dst.length,
        channel: "transfer",
        note: "",
      })
    })
  }
}

/** Accounts the world makes launder, chosen at random; their episodes over the next 2 days. */
export function plantLaunderers(s: MockState, share = 0.1, withinHours = 24) {
  const pool = s.accounts.filter((a) => a.status === "active")
  const bad = shuffle(pool).slice(
    0,
    Math.max(1, Math.round(pool.length * share)),
  )
  const patterns: Pattern[] = ["fan_in", "fan_out", "burst", "pass_through"]
  bad.forEach((a, i) => {
    a.pattern = patterns[i % 4]
    // One or two episodes in the next `withinHours`, often in the small hours.
    for (let e = 0; e < ri(1, 2); e++) {
      let t = s.clock + ri(1, Math.max(2, withinHours - 1)) * HOUR
      if (R() < 0.4) {
        const night = new Date(t)
        night.setHours(ri(0, 4), 0, 0, 0)
        if (night.getTime() > s.clock) t = night.getTime()
      }
      plan(s, a, t + ri(0, 50) * MIN)
    }
  })
  return bad.length
}

/** Moves every time in the world by `ms` (negative = earlier). `checks_from` is wall-clock
 * and stays. */
function shift(s: MockState, ms: number) {
  const iso = (v: string) => new Date(Date.parse(v) + ms).toISOString()
  s.clock += ms
  s.lastEval += ms
  for (const u of s.users) u.created_at = iso(u.created_at)
  for (const a of s.apps) {
    a.opened_at += ms
    if (a.submitted_at !== null) a.submitted_at += ms
    if (a.reviewer) a.reviewer.at = iso(a.reviewer.at)
  }
  for (const a of s.accounts) a.opened_at += ms
  for (const x of [...s.txns, ...s.pending, ...s.log]) x.at += ms
  for (const a of s.alerts) {
    a.opened_at += ms
    a.from += ms
    a.to += ms
    if (a.decision) a.decision.at += ms
  }
}

/** Moves the world forward `hours`: everyday payments, planned episodes, then the hourly checks.
 * The world never runs ahead of now: what would end in the future is moved back first, so the
 * new hours end now and nothing is dated tomorrow. */
export function simulate(s: MockState, hours: number) {
  const ahead = s.clock + hours * HOUR - Date.now()
  if (ahead > 0) shift(s, -ahead)
  const t1 = s.clock + hours * HOUR
  const active = s.accounts.filter((a) => a.status === "active")
  for (let t = s.clock; t < t1; t += 10 * MIN) {
    const lam = active.length * 0.03 * HOUR_LOAD[new Date(t).getHours()]
    let k = 0
    let p = Math.exp(-lam)
    let c = p
    const r = R()
    while (r > c && k < 8) {
      k++
      p *= lam / k
      c += p
    }
    for (let i = 0; i < k; i++) {
      const a = pick(active)
      const b = pick(active)
      if (a === b) continue
      const amt = Math.min(
        2e7,
        Math.max(2e4, Math.round(Math.exp(12.6 + gauss() * 0.9) / 1e3) * 1e3),
      )
      s.pending.push({
        at: t + ri(0, 9) * MIN,
        from: a.id,
        to: b.id,
        amount: amt,
        channel: pick(CHANNELS),
        note: randomNote(),
      })
    }
  }
  s.pending.sort((a, b) => a.at - b.at)
  while (s.pending.length && s.pending[0].at < t1) {
    const p = s.pending.shift() as Pending
    const from = p.from ? s.accounts.find((a) => a.id === p.from) : null
    if (from?.status === "locked") {
      log(
        s,
        "system",
        tx(
          `Blocked transfer of ${vndShort(p.amount)} from locked account ${from.number}.`,
          `Chặn lệnh chuyển ${vndShort(p.amount)} từ tài khoản đang khoá ${from.number}.`,
        ),
        { kind: "account", id: from.id },
        p.at,
      )
      continue
    }
    pushTxn(s, { ...p, at: Math.max(p.at, s.clock) })
  }
  s.clock = t1
  while (s.lastEval + 30 * MIN <= s.clock) {
    s.lastEval += 30 * MIN
    evaluate(s, s.lastEval - HOUR, s.lastEval)
  }
}

function getFeatures(): Record<string, { label: string; description: string }> {
  return {
    in_n: {
      label: tx("Unique senders", "Số tài khoản gửi đến"),
      description: tx(
        "Number of distinct accounts sending funds within one hour.",
        "Số tài khoản chuyển tiền vào trong một giờ.",
      ),
    },
    out_n: {
      label: tx("Unique recipients", "Số tài khoản nhận"),
      description: tx(
        "Number of distinct accounts receiving funds within one hour.",
        "Số tài khoản nhận tiền trong một giờ.",
      ),
    },
    n_out: {
      label: tx("Outgoing transfers", "Số lần chuyển đi"),
      description: tx(
        "Number of outgoing transactions within one hour.",
        "Số giao dịch gửi trong một giờ.",
      ),
    },
    pass: {
      label: tx("Pass-through ratio", "Tỷ lệ chuyển tiếp"),
      description: tx(
        "Ratio of outgoing to incoming funds within the same hour.",
        "Tỷ lệ tiền gửi đi so với tiền nhận trong cùng giờ.",
      ),
    },
    night: {
      label: tx("Late-night activity", "Giao dịch ban đêm"),
      description: tx(
        "Transactions made between midnight and 5:00 AM.",
        "Có giao dịch từ nửa đêm đến 5 giờ sáng.",
      ),
    },
    fresh: {
      label: tx("Account age", "Tuổi tài khoản"),
      description: tx(
        "Account opened less than 7 days ago.",
        "Tài khoản mở chưa đến 7 ngày.",
      ),
    },
    round: {
      label: tx("Round amounts", "Số tiền tròn"),
      description: tx(
        "Share of outgoing transfers in exact multiples of one million VND.",
        "Tỷ lệ giao dịch gửi có số tiền là bội của một triệu đồng.",
      ),
    },
  }
}

/** The four hard rules and the score for one account over [t0, t1). */
export function evaluate(s: MockState, t0: number, t1: number, only?: string) {
  const window = s.txns.filter((x) => x.at >= t0 && x.at < t1)
  const ids = new Set<string>()
  for (const x of window) {
    if (x.from) ids.add(x.from)
    if (x.to) ids.add(x.to)
  }
  for (const id of ids) {
    if (only && id !== only) continue
    const acc = s.accounts.find((a) => a.id === id)
    if (!acc) continue
    const accTxns = window.filter((x) => x.from === id || x.to === id)
    const ins = accTxns.filter((x) => x.to === id)
    const outs = accTxns.filter((x) => x.from === id)
    const sumIn = ins.reduce((a, x) => a + x.amount, 0)
    const sumOut = outs.reduce((a, x) => a + x.amount, 0)
    const ratio = sumIn ? sumOut / sumIn : 0
    const f = {
      in_n: new Set(ins.map((x) => x.from ?? "ext")).size,
      out_n: new Set(outs.map((x) => x.to ?? "ext")).size,
      n_out: outs.length,
      pass: sumIn >= 10e6 && ratio >= 0.9 && ratio <= 1.1 ? 1 : 0,
      night: accTxns.some((x) => new Date(x.at).getHours() < 5) ? 1 : 0,
      fresh: s.clock - acc.opened_at < 7 * 24 * HOUR ? 1 : 0,
      round:
        outs.length >= 3 &&
        outs.filter((x) => x.amount % 1e6 === 0).length / outs.length > 0.6
          ? 1
          : 0,
    }
    const rules: MockAlert["rules"] = []
    if (f.in_n >= 3)
      rules.push({
        code: "RAPID_FAN_IN",
        label: tx("Rapid fan-in", "Gom tiền"),
        detail: tx(
          `${f.in_n} accounts sent money within 1 hour`,
          `${f.in_n} tài khoản chuyển vào trong 1 giờ`,
        ),
      })
    if (f.out_n >= 5)
      rules.push({
        code: "RAPID_FAN_OUT",
        label: tx("Rapid fan-out", "Phân tán tiền nhanh"),
        detail: tx(
          `transferred to ${f.out_n} accounts within 1 hour`,
          `chuyển cho ${f.out_n} tài khoản trong 1 giờ`,
        ),
      })
    if (f.n_out >= 10)
      rules.push({
        code: "BURST_OUT",
        label: tx("Rapid burst out", "Chuyển dồn dập"),
        detail: tx(
          `${f.n_out} transfers within 1 hour`,
          `${f.n_out} lần chuyển trong 1 giờ`,
        ),
      })
    if (f.pass)
      rules.push({
        code: "PASS_THROUGH",
        label: tx("Pass-through", "Chuyển tiếp"),
        detail: tx(
          `received ${vndShort(sumIn)}, sent ${vndShort(sumOut)} (${Math.round(ratio * 100)}%) within the same hour`,
          `nhận ${vndShort(sumIn)}, chuyển đi ${vndShort(sumOut)} (${Math.round(ratio * 100)}%) trong cùng giờ`,
        ),
      })
    const interesting =
      rules.length > 0 || f.in_n >= 2 || f.out_n >= 3 || f.n_out >= 4
    if (!interesting) continue
    if (rules.length)
      log(
        s,
        "rule",
        tx(
          `${rules.map((r) => r.label).join(", ")}: account ${acc.number} (${rules.map((r) => r.detail).join("; ")}).`,
          `${rules.map((r) => r.label).join(", ")}: tài khoản ${acc.number} (${rules.map((r) => r.detail).join("; ")}).`,
        ),
        { kind: "account", id },
        t1,
      )
    const c: Record<string, number> = {
      in_n: 0.9 * Math.max(0, f.in_n - 2),
      out_n: 0.8 * Math.max(0, f.out_n - 2),
      n_out: 0.25 * Math.max(0, f.n_out - 3),
      pass: 2.4 * f.pass,
      night: 0.8 * f.night,
      fresh: 0.6 * f.fresh,
      round: 0.5 * f.round,
    }
    const z = -4 + Object.values(c).reduce((a, b) => a + b, 0) + gauss() * 0.5
    const score = 1 / (1 + Math.exp(-z))
    const scoreText = score.toLocaleString(intlLocale(), {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })
    acc.max_score = Math.max(acc.max_score ?? 0, score)
    log(
      s,
      "model",
      tx(
        `Score ${scoreText} for account ${acc.number}${score >= THRESHOLD ? " (above threshold)" : ""}.`,
        `Điểm ${scoreText} cho tài khoản ${acc.number}${score >= THRESHOLD ? " (vượt ngưỡng)" : ""}.`,
      ),
      { kind: "account", id },
      t1,
    )
    if (score < THRESHOLD) continue
    const features = getFeatures()
    const shap: MockAlert["shap"] = Object.entries(c)
      .filter(([, v]) => v > 0)
      .map(([k, v]) => ({ feature: k, label: features[k].label, value: v / 8 }))
      .sort((a, b) => b.value - a.value)
    const open = s.alerts.find((a) => a.account === id && a.status === "open")
    if (open) {
      const fresh = accTxns.filter((x) => !open.txns.includes(x.id))
      if (!fresh.length) continue
      open.txns.push(...fresh.map((x) => x.id))
      open.score = Math.max(open.score, score)
      open.rules = [
        ...open.rules,
        ...rules.filter((r) => !open.rules.some((o) => o.code === r.code)),
      ]
      open.to = t1
      open.shap = shap
      open.note = investigatorNote(
        open,
        s.txns.filter((x) => x.at >= open.from && x.at < open.to),
        f,
      )
      log(
        s,
        "agent",
        tx(
          `Updated note for ${open.id}: added ${fresh.length} transactions.`,
          `Cập nhật ghi chú ${open.id}: thêm ${fresh.length} giao dịch.`,
        ),
        { kind: "aml", id: open.id },
        t1,
      )
    } else {
      const alert: Omit<MockAlert, "note"> = {
        id: nextId(s, "AML-"),
        account: id,
        score,
        opened_at: t1,
        from: t0,
        to: t1,
        rules,
        shap,
        txns: accTxns.map((x) => x.id),
        status: "open",
        decision: null,
      }
      s.alerts.push({ ...alert, note: investigatorNote(alert, accTxns, f) })
      log(
        s,
        "model",
        tx(
          `Opened alert ${alert.id} for account ${acc.number}, score ${scoreText}.`,
          `Mở cảnh báo ${alert.id} cho tài khoản ${acc.number}, điểm ${scoreText}.`,
        ),
        { kind: "aml", id: alert.id },
        t1,
      )
      log(
        s,
        "agent",
        tx(
          `Reviewed ${accTxns.length} transactions and drafted a note for ${alert.id}.`,
          `Đã đọc ${accTxns.length} giao dịch và viết ghi chú cho ${alert.id}.`,
        ),
        { kind: "aml", id: alert.id },
        t1,
      )
    }
  }
}

function investigatorNote(
  alert: Omit<MockAlert, "note">,
  rows: MockTxn[],
  features: Record<string, number>,
): InvestigationNote {
  const sent = rows.filter((row) => row.from === alert.account)
  const received = rows.filter((row) => row.to === alert.account)
  const totals = (txns: MockTxn[]) =>
    txns.length
      ? [
          {
            amount: String(txns.reduce((sum, row) => sum + row.amount, 0)),
            currency: "VND",
          },
        ]
      : []
  const peers = [
    ...new Set([
      ...sent.flatMap((row) =>
        row.to && row.to !== alert.account ? [row.to] : [],
      ),
      ...received.flatMap((row) =>
        row.from && row.from !== alert.account ? [row.from] : [],
      ),
    ]),
  ]
  const lead = alert.shap[0]
  const noteId = `${alert.id}-${alert.to}`
  const featureMeta = getFeatures()
  return {
    note_id: noteId,
    alert_id: alert.id,
    facts: {
      account_id: alert.account,
      sent_count: sent.length,
      received_count: received.length,
      counterparty_count: peers.length,
      sent_totals: totals(sent),
      received_totals: totals(received),
      related_accounts: peers,
      related_total_paths: null,
    },
    reasons: [
      ...alert.rules.map((rule) => ({
        reason_code: rule.code,
        label: rule.label,
        description: rule.detail,
        value: tx("triggered", "kích hoạt"),
        direction: null,
        merged: 1,
      })),
      ...alert.shap.map(({ feature, label }) => ({
        reason_code: feature.toUpperCase(),
        label,
        description: featureMeta[feature].description,
        value: ["in_n", "out_n", "n_out"].includes(feature)
          ? String(features[feature])
          : null,
        direction: "increase" as const,
        merged: 1,
      })),
    ],
    summary: lead
      ? tx(
          `The model noted ${lead.label.toLocaleLowerCase(intlLocale())} as a factor increasing the risk score.`,
          `Mô hình ghi nhận ${lead.label.toLocaleLowerCase(intlLocale())} là một yếu tố làm tăng điểm rủi ro.`,
        )
      : null,
    tool_call_ids: [
      "account_summary",
      "amount_totals",
      "related_accounts",
      "reasons",
    ].map((tool) => `${noteId}/${tool}`),
    prompt_version: lead ? "investigator_system/v2" : null,
    provenance_checked: true,
  }
}

export function decideAlert(
  s: MockState,
  alert: MockAlert,
  action: "dismiss" | "watch" | "lock",
  note: string | null,
  by: string,
) {
  alert.status = "decided"
  alert.decision = { action, note, by, at: tick(s) }
  const acc = s.accounts.find((a) => a.id === alert.account)
  if (acc && action === "lock") acc.status = "locked"
  const label = {
    dismiss: t("action.dismiss"),
    watch: t("action.watch"),
    lock: t("action.lock"),
  }[action]
  log(
    s,
    "reviewer",
    tx(
      `${label} on alert ${alert.id}${acc ? ` (${acc.number})` : ""}. Decision recorded as a label for future training.`,
      `${label} theo cảnh báo ${alert.id}${acc ? ` (${acc.number})` : ""}. Quyết định được ghi làm nhãn cho lần học sau.`,
    ),
    { kind: "aml", id: alert.id },
  )
}

// ------------------------------------------------------------------ seed

function seed(): MockState {
  const now = Date.now()
  const s: MockState = {
    v: 5,
    clock: now - 32 * HOUR,
    lastEval: now - 30 * HOUR,
    users: [],
    apps: [],
    accounts: [],
    txns: [],
    pending: [],
    alerts: [],
    log: [],
    sessions: {},
    seq: 0,
  }
  const iso = (t: number) => new Date(t).toISOString()
  s.users.push({
    id: "u-reviewer",
    email: "reviewer@example.com",
    full_name: tx("Sample Reviewer", "Thẩm định viên Mẫu"),
    role: "reviewer",
    created_at: iso(now),
  })
  s.users.push({
    id: "u-demo",
    email: "khach@example.com",
    full_name: "Nguyễn Văn Mẫu",
    role: "applicant",
    created_at: iso(now),
  })
  for (let i = 0; i < 38; i++) {
    const holder = randomName()
    s.accounts.push({
      id: nextId(s, "A", 5),
      user_id: null,
      number: accountNumber(),
      holder,
      balance: ri(2, 80) * 1e6,
      status: "active",
      opened_at: s.clock - (R() < 0.15 ? ri(1, 5) : ri(30, 900)) * 24 * HOUR,
      pattern: null,
      max_score: null,
    })
  }
  // The demo customer already has an account, so their login lands on the account page;
  // new sign-ups go through the camera.
  {
    const demo = s.users.find((u) => u.id === "u-demo") as MockUser
    const app = startApp(s, demo)
    app.opened_at = s.clock - 3 * MIN
    app.fields = readFields(demo.full_name, app.id_number)
    Object.assign(app, runPolicy("GREEN"))
    app.submitted_at = s.clock
    app.status = "verified"
    openAccount(s, app)
  }
  // a week of decided applications before today, so the 7-day charts show a trend
  const week: [number, Outcome, "approve" | "reject" | null][] = [
    [6, "GREEN", null],
    [6, "AMBER", "approve"],
    [5, "GREEN", null],
    [5, "GREEN", null],
    [5, "RED", "reject"],
    [4, "GREEN", null],
    [3, "AMBER", "approve"],
    [3, "GREEN", null],
    [2, "GREEN", null],
    [2, "RED", "reject"],
    [2, "GREEN", null],
    [1, "AMBER", "approve"],
  ]
  for (const [daysAgo, outcome, action] of week) {
    const full_name = randomName()
    const u: MockUser = {
      id: nextId(s, "u-", 3),
      email: `mau${s.seq}@example.com`,
      full_name,
      role: "applicant",
      created_at: iso(s.clock - daysAgo * 24 * HOUR),
    }
    s.users.push(u)
    const app = startApp(s, u)
    app.opened_at = s.clock - daysAgo * 24 * HOUR - ri(0, 600) * MIN
    app.fields = readFields(full_name, app.id_number)
    Object.assign(app, runPolicy(outcome))
    app.submitted_at = app.opened_at + 3 * MIN
    app.status = action === "reject" ? "rejected" : "verified"
    if (app.status === "verified") openAccount(s, app)
    if (action)
      app.reviewer = {
        action,
        reason: null,
        by: "reviewer@example.com",
        at: iso(app.submitted_at + ri(20, 300) * MIN),
      }
    log(
      s,
      "policy",
      tx(
        `Application ${app.id} (${full_name}): ${outcome}.`,
        `Hồ sơ ${app.id} (${full_name}): ${outcome}.`,
      ),
      { kind: "kyc", id: app.id },
      app.submitted_at,
    )
  }
  // three applicants waiting for a reviewer
  for (const outcome of ["AMBER", "RED", "AMBER"] as Outcome[]) {
    const full_name = randomName()
    const u: MockUser = {
      id: nextId(s, "u-", 3),
      email: `mau${s.seq}@example.com`,
      full_name,
      role: "applicant",
      created_at: iso(s.clock),
    }
    s.users.push(u)
    const app = startApp(s, u)
    app.opened_at = s.clock - ri(10, 200) * MIN
    app.fields = readFields(full_name, app.id_number)
    Object.assign(app, runPolicy(outcome))
    app.submitted_at = app.opened_at + 3 * MIN
    app.status = "in_review"
    log(
      s,
      "policy",
      tx(
        `Application ${app.id} (${full_name}): ${outcome}.`,
        `Hồ sơ ${app.id} (${full_name}): ${outcome}.`,
      ),
      { kind: "kyc", id: app.id },
      app.submitted_at,
    )
  }
  plantLaunderers(s, 0.12, 27)
  simulate(s, 29)
  // The demo opens on a few alerts: if the model missed most episodes, run a few more.
  for (let i = 0; i < 3 && s.alerts.length < 2; i++) {
    plantLaunderers(s, 0.05, 2)
    simulate(s, 1)
  }
  return s
}
