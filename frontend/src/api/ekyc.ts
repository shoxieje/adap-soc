// The calls the pages make for everything the generated client (src/client) does not cover
// yet. They go through the same axios instance, so the base URL, the token and, in mock mode,
// the mock adapter apply to them exactly as to the generated services.

import { client } from "@/client/client.gen"
import { type IdempotencyHeaders, sendOnce } from "@/lib/idempotent"
import { MOCK } from "@/lib/role"
import * as real from "./real"
import type {
  Account,
  AccountSummary,
  AlertAction,
  AmlAlert,
  CardField,
  LiveSession,
  LogEntry,
  ModelInfo,
  MyApplication,
  MyTransaction,
  Page,
  QueueItem,
  ReviewAction,
  ReviewCase,
  Transaction,
} from "./types"

const http = () => client.instance
const get = async <T>(url: string, params?: object) =>
  (await http().get<T>(url, { params })).data
const write = <T>(method: "post" | "patch", url: string, body?: unknown) =>
  sendOnce(
    async (headers: IdempotencyHeaders) =>
      (await http()[method]<T>(url, body ?? {}, { headers })).data,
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
export const getLive = () =>
  MOCK ? get<LiveSession[]>("/api/v1/review/live") : real.getLive()
/** Real API only: a callback per "a live case changed" (SSE); the mock polls instead. */
export const watchLive = MOCK ? null : real.watchLive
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

export const getLog = (query: { actor?: string; q?: string }) =>
  get<LogEntry[]>("/api/v1/audit/log", query)
// The model card line is mock only until the API serves models.yaml.
export const getModel = async () =>
  MOCK ? get<ModelInfo>("/api/v1/aml/model") : null
