// The calls the pages make for everything the generated client (src/client) does not cover
// yet. They go through the same axios instance, so the base URL, the token and, in mock mode,
// the mock adapter apply to them exactly as to the generated services.

import { client } from "@/client/client.gen"
import { type IdempotencyHeaders, sendOnce } from "@/lib/idempotent"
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
  get<MyApplication | null>("/api/v1/onboarding/me")
export const confirmFields = (fields: Pick<CardField, "key" | "value">[]) =>
  write<MyApplication>("patch", "/api/v1/onboarding/me/fields", { fields })
export const submitApplication = () =>
  write<MyApplication>("post", "/api/v1/onboarding/me/submit")
export const restartApplication = () =>
  write<MyApplication>("post", "/api/v1/onboarding/me/restart")

export const getMyAccount = () => get<Account | null>("/api/v1/me/account")
export const getMyTransactions = () =>
  get<MyTransaction[]>("/api/v1/me/transactions")
export const transfer = (body: { to: string; amount: number; note: string }) =>
  write<MyTransaction>("post", "/api/v1/me/transfers", body)
export const findPayee = (number: string) =>
  get<{ number: string; holder: string } | null>("/api/v1/me/payees", {
    number,
  })

// ------------------------------------------------------------------ staff

export const getQueue = () => get<QueueItem[]>("/api/v1/review/queue")
export const getLive = () => get<LiveSession[]>("/api/v1/review/live")
export const getCase = (id: string) =>
  get<ReviewCase>(`/api/v1/review/cases/${id}`)
export const decideCase = (
  id: string,
  body: { action: ReviewAction; reason: string | null },
) => write<ReviewCase>("post", `/api/v1/review/cases/${id}/decision`, body)

export const getAlert = (id: string) =>
  get<AmlAlert>(`/api/v1/aml/alerts/${id}`)
export const decideAlert = (
  id: string,
  body: { action: AlertAction; note: string | null },
) => write<AmlAlert>("post", `/api/v1/aml/alerts/${id}/decision`, body)

export interface AccountQuery {
  q?: string
  status?: "all" | "active" | "locked" | "alert"
  sort?: keyof AccountSummary
  dir?: "asc" | "desc"
}
export const getAccounts = (query: AccountQuery) =>
  get<Page<AccountSummary>>("/api/v1/aml/accounts", query)
export const getAccount = (id: string) =>
  get<{
    account: AccountSummary
    transactions: Transaction[]
    alerts: string[]
  }>(`/api/v1/aml/accounts/${id}`)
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
export const getNames = () =>
  get<Record<string, { holder: string; number: string }>>(
    "/api/v1/aml/accounts/names",
  )

export const getLog = (query: { actor?: string; q?: string }) =>
  get<LogEntry[]>("/api/v1/audit/log", query)
export const getModel = () => get<ModelInfo>("/api/v1/aml/model")
