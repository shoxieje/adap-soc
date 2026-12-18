// The staff and applicant calls against the real API (`/api/v1/cases`, `/onboarding/sessions`),
// turned into the shapes the pages use (api/types.ts). Mock mode never comes
// here: the mock adapter answers the shapes directly. A field the API does not send yet stays
// empty, and the page leaves that part out.

import { AxiosError } from "axios"
import type { CapturePublic, CardCapturePublic } from "@/client"

import {
  type AccountSummary as ApiAccountSummary,
  type Decision as ApiDecision,
  type QueueItem as ApiQueueItem,
  BankService,
  type CasePage,
  CasesService,
  DemoService,
  OnboardingService,
  PipelineService,
  type PipelineStatus,
  ReplayService,
  type StandardTransaction,
} from "@/client"
import { client } from "@/client/client.gen"
import { t } from "@/lib/i18n"
import { sendOnce } from "@/lib/idempotent"
import { TOKEN } from "@/lib/role"
import type {
  Account,
  AccountSummary,
  AlertAction,
  AmlAlert,
  CardField,
  CaseImage,
  CheckResult,
  Decision,
  Page as ListPage,
  MyApplication,
  MyTransaction,
  QueueItem,
  ReviewAction,
  ReviewCase,
  Transaction,
} from "./types"

// Fields the API adds to a case page; read loosely so an older API still renders.
type Extra = {
  applicant?: { full_name?: string; email?: string; masked_id?: string } | null
  checks?: CheckResult[] | null
  fields?: CardField[] | null
}
type Page = CasePage &
  Extra & {
    labels?: Record<string, string> | null
  }
type Item = ApiQueueItem & { title?: string; subtitle?: string }

const reviewerDecision = (decisions: ApiDecision[]) =>
  [...decisions].reverse().find((d) => d.decided_by === "reviewer") ?? null
// A decision sent without a reason carries its action as the code: that is not a reason.
const reasonOf = (d: ApiDecision) =>
  d.reason_code && d.reason_code !== d.action ? d.reason_code : null
const policyDecision = (decisions: ApiDecision[]) =>
  decisions.find((d) => d.decided_by === "policy") ?? decisions[0] ?? null

// ------------------------------------------------------------------ staff

export async function getQueue(): Promise<QueueItem[]> {
  const read = (kind: "onboarding" | "transaction_alert") =>
    CasesService.readQueue({ query: { kind, limit: 500 } }).then(
      (r) => r.data as Item[],
    )
  const [kyc, aml] = await Promise.all([
    read("onboarding"),
    read("transaction_alert"),
  ])
  return [...kyc, ...aml]
    .map(
      (q): QueueItem => ({
        kind: q.case.kind === "onboarding" ? "kyc" : "aml",
        id: q.case.case_id,
        title: q.title ?? q.case.case_id,
        // A KYC row reads its decision's reason ("Ảnh giấy tờ bị mờ"), not the kind.
        subtitle:
          q.decision?.label ||
          q.subtitle ||
          (q.case.kind === "onboarding"
            ? t("api.onboarding")
            : t("api.aml_alert")),
        outcome:
          q.case.kind === "onboarding" ? (q.decision?.outcome ?? null) : null,
        decided_by:
          q.case.kind === "onboarding"
            ? (q.decision?.decided_by ?? null)
            : null,
        reasons: q.decision?.flags?.length ?? 0,
        checks: q.checks ?? null,
        score: q.alert?.score ?? null,
        threshold: q.alert?.threshold ?? null,
        opened_at: q.case.opened_at,
        status: q.case.status === "decided" ? "decided" : "open",
      }),
    )
    .sort((a, b) => b.opened_at.localeCompare(a.opened_at))
}

function imageLabels(): Record<string, string> {
  return {
    card_front: t("api.card_front"),
    card_back: t("api.card_back"),
    face: t("api.face_photo"),
  }
}

async function images(caseId: string): Promise<CaseImage[]> {
  const base = client.getConfig().baseURL ?? ""
  const r = await CasesService.readCaseImages({ path: { case_id: caseId } })
  const got = new Map(r.data.images.map((i) => [i.kind, `${base}${i.url}`]))
  return Object.entries(imageLabels()).map(([kind, label]) => ({
    label,
    src: got.get(kind as "card_front") ?? null,
  }))
}

const traceIdOf = (decisions: ApiDecision[]) =>
  decisions
    .map((d) => (d as ApiDecision & { trace_id?: string | null }).trace_id)
    .find((t): t is string => typeof t === "string" && t.length > 0) ?? null

const decision = (
  d: ApiDecision | null,
  traceId: string | null = null,
): Decision => ({
  outcome: d?.outcome ?? "AMBER",
  label: d?.label ?? "",
  decided_by: d?.decided_by ?? "policy",
  rule_trace: (d?.rule_trace ?? []) as Decision["rule_trace"],
  flags: d?.flags ?? [],
  policy_version: d?.policy_version ?? "",
  trace_id:
    (d as (ApiDecision & { trace_id?: string | null }) | null)?.trace_id ??
    traceId,
})

export async function getCase(id: string): Promise<ReviewCase> {
  const [page, imgs] = await Promise.all([
    CasesService.readCase({ path: { case_id: id } }).then(
      (r) => r.data as Page,
    ),
    images(id).catch(() => []),
  ])
  const mine = reviewerDecision(page.decisions)
  const summary = page.explanation?.summary
  return {
    id,
    applicant: {
      id: page.case.applicant_id ?? "",
      full_name: page.applicant?.full_name ?? id,
      email: page.applicant?.email ?? "",
      masked_id: page.applicant?.masked_id ?? "",
    },
    status:
      mine?.action === "approve" ? "verified" : mine ? "rejected" : "in_review",
    opened_at: page.case.opened_at,
    images: imgs,
    fields: page.fields ?? [],
    results: page.checks ?? [],
    decision: decision(
      policyDecision(page.decisions),
      page.trace_id ?? traceIdOf(page.decisions),
    ),
    explanation: typeof summary === "string" ? summary : "",
    reviewer_decision:
      mine?.action != null
        ? {
            action: mine.action,
            reason: reasonOf(mine),
            by: "",
            at: page.case.opened_at,
          }
        : null,
    trace: [],
  }
}

/** Take the case, then record the decision; the API wants a claim before a decision. */
async function claimAndDecide(
  caseId: string,
  action: ReviewAction,
  reason: string | null,
) {
  try {
    await sendOnce((headers) =>
      CasesService.claim({ headers, path: { case_id: caseId } }),
    )
  } catch (err) {
    // Already claimed (by this reviewer, or decided): the decision call says which.
    if (!(err instanceof AxiosError && err.response?.status === 409)) throw err
  }
  await sendOnce((headers) =>
    CasesService.decide({
      headers,
      path: { case_id: caseId },
      body: { action, reason_code: reason?.trim() || action },
    }),
  )
}

export async function decideCase(
  id: string,
  body: { action: ReviewAction; reason: string | null },
) {
  await claimAndDecide(id, body.action, body.reason)
  return getCase(id)
}

// An alert is decided with the same three actions as a case: clear it, look again, or act.
const ALERT_TO_ACTION: Record<AlertAction, ReviewAction> = {
  dismiss: "approve",
  watch: "request_documents",
  lock: "reject",
}
const ACTION_TO_ALERT: Record<ReviewAction, AlertAction> = {
  approve: "dismiss",
  request_documents: "watch",
  reject: "lock",
}

type ShapTerm = { feature: string; shap: number }
function shap(page: CasePage): AmlAlert["shap"] {
  const items = (page.explanation?.items ?? []) as {
    contributions?: ShapTerm[]
  }[]
  const sum = new Map<string, number>()
  for (const t of items)
    for (const c of t.contributions ?? [])
      sum.set(c.feature, (sum.get(c.feature) ?? 0) + c.shap)
  return [...sum]
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))
    .slice(0, 5)
    .map(([feature, value]) => ({
      feature,
      code: page.reason_codes?.[feature] ?? null,
      label: page.labels?.[feature] ?? feature,
      value,
    }))
}

export async function getAlert(id: string): Promise<AmlAlert> {
  const page = (await CasesService.readCase({ path: { case_id: id } }))
    .data as Page
  const a = page.alert
  const mine = reviewerDecision(page.decisions)
  const transactions: Transaction[] = (page.transactions ?? []).map(
    bankTransaction,
  )
  const account = a?.account_id ?? id
  return {
    id,
    account: {
      id: account,
      number: account,
      holder: account,
      balance: 0,
      status: "active",
      opened_at: page.case.opened_at,
      max_score: a?.score ?? null,
      open_alerts: 1,
      txn_count: transactions.length,
    },
    score: a?.score ?? 0,
    threshold: a?.threshold ?? 0,
    opened_at: a?.opened_at ?? page.case.opened_at,
    window: {
      from: a?.window_start ?? page.case.opened_at,
      to: a?.window_end ?? page.case.opened_at,
    },
    rules: (a?.velocity_rule_hits ?? []).map((code) => ({
      code,
      label: page.labels?.[code] ?? code,
      detail: "",
      legal_refs: page.rule_legal_refs?.[code] ?? [],
    })),
    shap: shap(page),
    transactions,
    onward: [],
    note: page.notes?.slice(-1)[0] ?? null,
    trace_id: page.trace_id ?? traceIdOf(page.decisions),
    trace_root: page.trace_root ?? null,
    trace: [],
    status: page.case.status === "decided" ? "decided" : "open",
    decision:
      mine?.action != null
        ? {
            action: ACTION_TO_ALERT[mine.action],
            note: reasonOf(mine),
            by: "",
            at: page.case.opened_at,
          }
        : null,
  }
}

export async function decideAlert(
  id: string,
  body: { action: AlertAction; note: string | null },
) {
  await claimAndDecide(id, ALERT_TO_ACTION[body.action], body.note)
  return getAlert(id)
}

export async function investigateAlert(caseId: string) {
  return (
    await sendOnce((headers) =>
      CasesService.investigateCase({ headers, path: { case_id: caseId } }),
    )
  ).data
}

// ------------------------------------------------------------------ applicant

// The API keeps captures by id and decides a session once all three are sent; until then the
// captured ids live in this browser, one draft per signed-in person (the token's `sub`), so the
// next person on a shared browser starts their own.
const draftKey = () => {
  try {
    const token = localStorage.getItem(TOKEN) ?? ""
    const sub = JSON.parse(
      atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")),
    ).sub
    return `onboarding-draft:${sub}`
  } catch {
    return "onboarding-draft"
  }
}
type Draft = {
  recovery_version?: number
  sample?: string // demo: the prepared applicant shown in place of the camera
  card_front?: string
  card_back?: string
  liveness_capture?: string
  case_id?: string
}
const draft = (): Draft => {
  try {
    return JSON.parse(localStorage.getItem(draftKey()) ?? "{}") as Draft
  } catch {
    return {}
  }
}
const saveDraft = (d: Draft) => {
  try {
    localStorage.setItem(draftKey(), JSON.stringify(d))
  } catch {
    // private window: the draft lives for this page only
  }
}

export function rememberCapture(
  kind: "front" | "back" | "selfie",
  captureId: string,
) {
  const key = {
    front: "card_front",
    back: "card_back",
    selfie: "liveness_capture",
  }[kind] as keyof Draft
  saveDraft({ ...draft(), [key]: captureId })
}

const STATUS: Record<string, MyApplication["status"]> = {
  submitted: "checking",
  in_review: "in_review",
  approved: "verified",
  rejected: "rejected",
}

export async function getMyApplication(): Promise<MyApplication | null> {
  const d = draft()
  if (d.case_id) {
    let s: Awaited<ReturnType<typeof OnboardingService.readSession>>["data"]
    try {
      s = (
        await OnboardingService.readSession({
          path: { case_id: d.case_id },
        })
      ).data
    } catch (e) {
      // not this person's (or erased): forget it and start again
      if (e instanceof AxiosError && e.response?.status === 404) {
        saveDraft({})
        return null
      }
      throw e
    }
    if (["retake", "unsupported", "uncertain"].includes(s.status)) {
      // Asked for a new card: start again at the card, keep the face and the case.
      const current =
        d.recovery_version === s.card_retakes
          ? d
          : {
              liveness_capture: d.liveness_capture,
              case_id: d.case_id,
              recovery_version: s.card_retakes,
            }
      saveDraft(current)
      return {
        id: s.case_id,
        status: "collecting",
        captured: {
          front: !!current.card_front,
          back: !!current.card_back,
          selfie: !!current.liveness_capture,
        },
        fields: null,
        submitted_at: null,
        message: s.message,
      }
    }
    return {
      id: s.case_id,
      status: STATUS[s.status] ?? "in_review",
      captured: { front: true, back: true, selfie: true },
      fields: null,
      submitted_at: null,
      message: s.status === "rejected" ? s.message : null,
    }
  }
  if (!d.card_front) return null
  return {
    id: "",
    status: "collecting",
    captured: {
      front: !!d.card_front,
      back: !!d.card_back,
      selfie: !!d.liveness_capture,
    },
    fields: null,
    submitted_at: null,
    message: null,
  }
}

export async function submitApplication(): Promise<MyApplication> {
  const d = draft()
  if (!d.card_front || !d.card_back || !d.liveness_capture)
    throw new Error("Captures missing")
  const s = d.case_id
    ? (
        await sendOnce((headers) =>
          OnboardingService.retakeCard({
            headers,
            path: { case_id: d.case_id as string },
            body: {
              card_front: d.card_front as string,
              card_back: d.card_back as string,
            },
          }),
        )
      ).data
    : (
        await sendOnce((headers) =>
          OnboardingService.submit({
            headers,
            body: {
              card_front: d.card_front as string,
              card_back: d.card_back as string,
              liveness_capture: d.liveness_capture as string,
            },
          }),
        )
      ).data
  // the sample was this application's: a later one starts with the camera
  saveDraft({ ...d, sample: undefined, case_id: s.case_id })
  return (await getMyApplication()) as MyApplication
}

export async function restartApplication(): Promise<MyApplication | null> {
  saveDraft({})
  return null
}

export async function submitForReview(
  side: "front" | "back",
  captureId: string,
): Promise<MyApplication> {
  rememberCapture(side, captureId)
  const d = draft()
  const body = {
    card_front: d.card_front,
    card_back: d.card_back,
    review_requested: true,
  }
  const response = await sendOnce((headers) =>
    d.case_id
      ? OnboardingService.retakeCard({
          headers,
          path: { case_id: d.case_id },
          body,
        })
      : OnboardingService.submit({ headers, body }),
  )
  saveDraft({ ...d, sample: undefined, case_id: response.data.case_id })
  return (await getMyApplication()) as MyApplication
}

/** A prepared applicant (demo only): a fresh draft that the wizard walks step by step, showing
 * the sample's images in place of the camera. Nothing is sent until a step's button. */
export function chooseSample(id: string) {
  saveDraft({ sample: id })
}
export const chosenSample = (): string | null => draft().sample ?? null
export function clearSample() {
  const { sample: _, ...rest } = draft()
  saveDraft(rest)
}

/** One sample image (card side or face frame) as an object URL: the API wants the token. */
export async function sampleImage(path: string): Promise<string> {
  const { data } = await client.instance.get<Blob>(
    `/api/v1/demo/samples/${path}`,
    {
      baseURL: client.getConfig().baseURL || undefined,
      responseType: "blob",
    },
  )
  return URL.createObjectURL(data)
}
export async function sampleFrames(id: string): Promise<number> {
  const { data } = await DemoService.readFace({ path: { sample_id: id } })
  return data.frames
}

/** The step's capture from the sample, through the same ingest as the camera's upload. */
export async function takeSampleStep(
  id: string,
  step: "front" | "back" | "selfie",
): Promise<CapturePublic | CardCapturePublic> {
  const { data } = await sendOnce((headers) =>
    step === "selfie"
      ? DemoService.takeFace({ headers, path: { sample_id: id } })
      : DemoService.takeCard({ headers, path: { sample_id: id, side: step } }),
  )
  return data
}

// ------------------------------------------------------------------ the bank

/** IBM AML payment formats in plain customer-friendly labels. */
function formatLabels(): Record<string, string> {
  return {
    ACH: t("api.format.ACH"),
    Wire: t("api.format.Wire"),
    Cheque: t("api.format.Cheque"),
    "Credit Card": t("api.format.Credit Card"),
    Cash: t("api.format.Cash"),
    Reinvestment: t("api.format.Reinvestment"),
    Bitcoin: t("api.format.Bitcoin"),
  }
}
const CHANNEL: Record<string, Transaction["channel"]> = {
  "Credit Card": "card",
  Cash: "deposit",
}

function bankTransaction(t: StandardTransaction): Transaction {
  return {
    id: t.id,
    at: t.at,
    from: t.from_account,
    to: t.to_account,
    amount: Number(t.amount_usd),
    currency: "USD",
    channel: CHANNEL[t.format] ?? "transfer",
    note: formatLabels()[t.format] ?? t.format,
  }
}

export async function getMyAccount(): Promise<Account | null> {
  // the generated client turns a null body into {}: no id, no account
  const a = (await BankService.readMyAccount()).data
  if (!a?.id) return null
  return {
    id: a.id,
    number: a.id,
    holder: a.holder,
    status: a.status,
    opened_at: a.opened_at ?? "",
  }
}

export async function getMyTransactions(): Promise<MyTransaction[]> {
  const rows = (await BankService.readMyTransactions()).data
  return rows.map((t) => ({
    ...bankTransaction(t),
    direction: t.direction,
    counterparty: t.counterparty,
  }))
}

const summary = (a: ApiAccountSummary): AccountSummary => ({
  id: a.id,
  number: a.id,
  holder: a.holder,
  email: a.email,
  status: a.status,
  opened_at: a.opened_at ?? "",
  max_score: a.max_score ?? null,
  open_alerts: a.open_alerts,
  txn_count: a.txn_count,
})

export async function getAccounts(query: {
  q?: string
  status?: "all" | "active" | "locked" | "alert"
  sort?: string
  dir?: "asc" | "desc"
  offset?: number
  limit?: number
}): Promise<ListPage<AccountSummary>> {
  const page = (await BankService.readAccounts({ query })).data
  return { items: page.items.map(summary), total: page.total }
}

export async function getAccount(id: string) {
  const d = (await BankService.readAccount({ path: { account_id: id } })).data
  return {
    account: summary(d.account),
    transactions: d.transactions.map(bankTransaction),
    alerts: d.alerts,
    names: Object.fromEntries(
      Object.entries(d.holders).map(([acc, holder]) => [
        acc,
        { holder, number: acc },
      ]),
    ),
  }
}

// ------------------------------------------------------------------ admin pipeline & replay

export async function getPipelineStatus(): Promise<PipelineStatus> {
  return (await PipelineService.readPipeline()).data
}

export async function seedOnboarding(count?: number) {
  return (
    await sendOnce((headers) =>
      PipelineService.seedOnboarding({
        headers,
        body: { count: count ?? null },
      }),
    )
  ).data
}

export async function populateBank(replace = false) {
  return (
    await sendOnce((headers) =>
      PipelineService.populateBank({ headers, body: { replace } }),
    )
  ).data
}

export async function getReplayClock() {
  return (await ReplayService.readClock()).data
}

export async function resetReplayClock(businessStart: string) {
  return (
    await sendOnce((headers) =>
      ReplayService.reset({
        headers,
        body: { business_start: businessStart },
      }),
    )
  ).data
}

export async function advanceReplayClock() {
  return (await sendOnce((headers) => ReplayService.advance({ headers }))).data
}
