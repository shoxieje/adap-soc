// The calls the pages make for everything the generated client (src/client) does not cover
// yet. They go through the same axios instance, so the base URL, the token and, in mock mode,
// the mock adapter apply to them exactly as to the generated services.

import type {
  AmlRules,
  AssistantContext,
  ChatFeedbackRequest,
  ChatFeedbackResponse,
  ChatRequest,
  ChatResponse,
  ClockPublic,
  Conversation,
  ConversationDeleted,
  ConversationList,
  ConversationSummary,
  PipelineStatus,
  SystemInfo,
} from "@/client"
import { client } from "@/client/client.gen"
import { type IdempotencyHeaders, sendOnce } from "@/lib/idempotent"
import { MOCK } from "@/lib/role"
import * as real from "./real"
import type {
  Account,
  AccountSummary,
  AiCall,
  AiCallQuery,
  AlertAction,
  AmlAlert,
  AmlNetwork,
  CardField,
  LogEntry,
  ModelInfo,
  MyApplication,
  MyTransaction,
  Overview,
  Page,
  Paged,
  QueueItem,
  ReviewAction,
  ReviewCase,
  TraceDetail,
  TraceQuery,
  TraceRow,
  TraceUser,
  Transaction,
} from "./types"

const http = () => client.instance
// The API's address: the generated client keeps it in its own config, not on the axios
// instance, so a hand-written call names it (empty in mock mode and behind one origin).
const baseURL = () => client.getConfig().baseURL || undefined
// Lists go as repeated keys (`name=a&name=b`), as FastAPI reads them.
const get = async <T>(url: string, params?: object) =>
  (
    await http().get<T>(url, {
      baseURL: baseURL(),
      params,
      paramsSerializer: { indexes: null },
    })
  ).data
const write = <T>(
  method: "post" | "patch" | "delete",
  url: string,
  body?: unknown,
) =>
  sendOnce(
    async (headers: IdempotencyHeaders) =>
      (
        await http().request<T>({
          method,
          url,
          data: method === "delete" ? undefined : (body ?? {}),
          baseURL: baseURL(),
          headers,
        })
      ).data,
  )

// ------------------------------------------------------------------ applicant

export const getMyApplication = () =>
  MOCK
    ? get<MyApplication | null>("/api/v1/onboarding/me")
    : real.getMyApplication()
export const confirmFields = (fields: Pick<CardField, "key" | "value">[]) =>
  write<MyApplication>("patch", "/api/v1/onboarding/me/fields", { fields })
export const submitApplication = () =>
  MOCK
    ? write<MyApplication>("post", "/api/v1/onboarding/me/submit")
    : real.submitApplication()
export const restartApplication = () =>
  MOCK
    ? write<MyApplication | null>("post", "/api/v1/onboarding/me/restart")
    : real.restartApplication()
/** Prepared applicants for a demo: the same checks, no camera. An API without them answers
 * an empty list, and the link to them does not show. */
export interface Sample {
  id: string
  label: string
  hint: string
}
export const getSamples = () =>
  get<Sample[]>("/api/v1/demo/samples").catch(() => [] as Sample[])
/** Mock mode answers a picked sample at once; the real API walks it step by step. */
export const pickSample = (id: string) =>
  write<MyApplication>("post", `/api/v1/demo/samples/${id}`)
export const {
  chooseSample,
  chosenSample,
  clearSample,
  sampleImage,
  sampleFrames,
  takeSampleStep,
} = real
/** The real API keeps each capture by id until the three are sent together. */
export const rememberCapture = MOCK ? () => {} : real.rememberCapture
export const submitForReview = real.submitForReview

export const getMyAccount = () =>
  MOCK ? get<Account | null>("/api/v1/me/account") : real.getMyAccount()
export const getMyTransactions = () =>
  MOCK
    ? get<MyTransaction[]>("/api/v1/me/transactions")
    : real.getMyTransactions()
export const transfer = (body: { to: string; amount: number; note: string }) =>
  write<MyTransaction>("post", "/api/v1/me/transfers", body)
export const findPayee = (number: string) =>
  get<{ number: string; holder: string } | null>("/api/v1/me/payees", {
    number,
  })

// ------------------------------------------------------------------ staff

export const getQueue = () =>
  MOCK ? get<QueueItem[]>("/api/v1/review/queue") : real.getQueue()
/** Undecided cases of each kind, for the staff menu. */
export const getOpenCounts = async (): Promise<{
  kyc: number
  aml: number
}> => {
  if (MOCK) {
    const queue = await getQueue()
    const open = (kind: QueueItem["kind"]) =>
      queue.filter((q) => q.kind === kind && q.status === "open").length
    return { kyc: open("kyc"), aml: open("aml") }
  }
  const c = await get<{ onboarding: number; transaction_alert: number }>(
    "/api/v1/cases/open-counts",
  )
  return { kyc: c.onboarding, aml: c.transaction_alert }
}
export const getCase = (id: string) =>
  MOCK ? get<ReviewCase>(`/api/v1/review/cases/${id}`) : real.getCase(id)
export const decideCase = (
  id: string,
  body: { action: ReviewAction; reason: string | null },
) =>
  MOCK
    ? write<ReviewCase>("post", `/api/v1/review/cases/${id}/decision`, body)
    : real.decideCase(id, body)

export const getAlert = (id: string) =>
  MOCK ? get<AmlAlert>(`/api/v1/aml/alerts/${id}`) : real.getAlert(id)
export const decideAlert = (
  id: string,
  body: { action: AlertAction; note: string | null },
) =>
  MOCK
    ? write<AmlAlert>("post", `/api/v1/aml/alerts/${id}/decision`, body)
    : real.decideAlert(id, body)
export const investigateAlert = (caseId: string) =>
  MOCK
    ? Promise.resolve({ case_id: caseId, job_id: 0, status: "done" })
    : real.investigateAlert(caseId)

/** The open alerts as clusters of accounts; the mock and the API answer the same shape. */
export const getNetwork = () => get<AmlNetwork>("/api/v1/aml/network")

export interface AccountQuery {
  q?: string
  status?: "all" | "active" | "locked" | "alert"
  sort?: keyof AccountSummary
  dir?: "asc" | "desc"
  offset?: number
  limit?: number
}
export const getAccounts = (query: AccountQuery) =>
  MOCK
    ? get<Page<AccountSummary>>("/api/v1/aml/accounts", query)
    : real.getAccounts(query)
/** One account; the real API also names the holder of every account on it. */
export const getAccount = (
  id: string,
): Promise<{
  account: AccountSummary
  transactions: Transaction[]
  alerts: string[]
  names?: Names
}> =>
  MOCK
    ? get<{
        account: AccountSummary
        transactions: Transaction[]
        alerts: string[]
      }>(`/api/v1/aml/accounts/${id}`)
    : real.getAccount(id)
export const unlockAccount = (id: string) =>
  write<AccountSummary>("post", `/api/v1/aml/accounts/${id}/unlock`)

export interface TransactionQuery {
  q?: string
  flagged?: boolean
  channel?: Transaction["channel"] | ""
  min?: number
  account?: string
  sort?: "at" | "amount"
  dir?: "asc" | "desc"
  limit?: number
}
export const getTransactions = (query: TransactionQuery) =>
  get<Page<Transaction & { alert: string | null }>>(
    "/api/v1/aml/transactions",
    query,
  )
type Names = Record<string, { holder: string; number: string }>
// Account names are mock only: the real alert shows account ids.
export const getNames = async (): Promise<Names> =>
  MOCK ? get<Names>("/api/v1/aml/accounts/names") : {}

// The event log is the mock's only: the real API keeps its audit chain unread for now.
export const getLog = async (query: { actor?: string; q?: string }) =>
  MOCK ? get<LogEntry[]>("/api/v1/audit/log", query) : ([] as LogEntry[])

// Traces: our own store of every run's steps, time, tokens and cost. The mock and the API
// answer the same paths and shapes.
export const getTraces = (query: TraceQuery) =>
  get<Paged<TraceRow>>("/api/v1/traces", query)
/** `root`: only that span's subtree (an alert's own investigation in its day's trace). */
export const getTrace = (id: string, root?: string | null) =>
  get<TraceDetail>(
    `/api/v1/traces/${encodeURIComponent(id)}`,
    root ? { root } : undefined,
  )
export const getTraceUsers = (query: {
  q?: string
  sort?: "cost_usd" | "traces" | "last_at"
  dir?: "asc" | "desc"
  offset?: number
  limit?: number
}) => get<Paged<TraceUser>>("/api/v1/trace-users", query)
export const getAiCalls = (query: AiCallQuery) =>
  get<Paged<AiCall>>("/api/v1/ai-calls", query)
export const getOverview = (range: { from?: string; to?: string }) =>
  get<Overview>("/api/v1/metrics/overview", range)
/** What this deployment runs: environment, policy version, LLM and the pinned models. */
export const getSystem = () => get<SystemInfo>("/api/v1/system")
/** The API's liveness probe (the same one the container healthcheck calls). */
export const getHealth = () => get<boolean>("/api/v1/utils/health-check/")
// The model card line is mock only until the API serves models.yaml.
export const getModel = async () =>
  MOCK ? get<ModelInfo>("/api/v1/aml/model") : null

// ------------------------------------------------------------------ admin pipeline & replay

export const getPipelineStatus = async (): Promise<PipelineStatus> =>
  MOCK
    ? get<PipelineStatus>("/api/v1/admin/pipeline")
    : real.getPipelineStatus()

export const seedOnboarding = async (count?: number) =>
  MOCK
    ? { enqueued: 0, case_ids: [], rejected: [] }
    : real.seedOnboarding(count)

export const populateBank = async (replace = false) =>
  MOCK
    ? { run_id: "mock", job_id: 0, status: "done" }
    : real.populateBank(replace)

// The mock world runs on today's clock, not the replay's: it has no replay run.
const NO_REPLAY: ClockPublic = {
  run_id: null,
  business_date: null,
  next_business_date: null,
  next_kind: null,
  job: null,
  days: [],
}

export const getReplayClock = async () =>
  MOCK ? NO_REPLAY : real.getReplayClock()

export const resetReplayClock = async (businessStart: string) =>
  MOCK ? NO_REPLAY : real.resetReplayClock(businessStart)

export const advanceReplayClock = async () =>
  MOCK
    ? {
        run_id: "mock",
        business_date: "",
        kind: "validation" as const,
        job_id: 0,
      }
    : real.advanceReplayClock()

// ------------------------------------------------------------------ reviewer assistant

/** Every AML rule code as the assistant explains it (the rules page a rule citation opens). */
export const getAmlRules = () => get<AmlRules>("/api/v1/aml-rules")

/** Loaded replay window and catalog counts for the reviewer assistant. */
export const getAssistantContext = () =>
  get<AssistantContext>("/api/v1/assistant/context")

/** Send a question to the reviewer assistant (idempotent write via sendOnce, D-039). */
export const sendChatMessage = (body: ChatRequest) =>
  write<ChatResponse>("post", "/api/v1/chat", body)

/** The reviewer's own stored conversations, newest first. */
export const listConversations = () =>
  get<ConversationList>("/api/v1/assistant/conversations")

/** One stored conversation with its turns in the shape `sendChatMessage` answers. */
export const getConversation = (id: string) =>
  get<Conversation>(`/api/v1/assistant/conversations/${encodeURIComponent(id)}`)

export const renameConversation = (id: string, title: string) =>
  write<ConversationSummary>(
    "patch",
    `/api/v1/assistant/conversations/${encodeURIComponent(id)}`,
    { title },
  )

export const deleteConversation = (id: string) =>
  write<ConversationDeleted>(
    "delete",
    `/api/v1/assistant/conversations/${encodeURIComponent(id)}`,
  )

/** Record thumbs-up / thumbs-down feedback on a assistant answer (D-039). */
export const sendChatFeedback = (body: ChatFeedbackRequest) =>
  write<ChatFeedbackResponse>("post", "/api/v1/feedback", body)
