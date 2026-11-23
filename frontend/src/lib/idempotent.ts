// Idempotent writes (D-039). Every call that changes state on the server goes through
// sendOnce(): one Idempotency-Key per user intent, the same key on every retry, so a retry
// after a lost answer gets the first answer back instead of doing the work twice.

import { AxiosError } from "axios"

export type IdempotencyHeaders = { "Idempotency-Key": string }

const ATTEMPTS = 3
const BACKOFF_MS = 1000 // then 2000

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms))

/** Only an answer that never arrived, a server error, or a first call still running is
 * retried; any other answer from the server is the answer. */
export function retryable(err: unknown): boolean {
  if (!(err instanceof AxiosError)) return false
  const status = err.response?.status
  if (status === undefined) return true
  if (status >= 500) return true
  const detail = (err.response?.data as { detail?: { code?: unknown } })?.detail
  return status === 409 && detail?.code === "IDEMPOTENCY_IN_PROGRESS"
}

export async function sendOnce<T>(
  send: (headers: IdempotencyHeaders) => Promise<T>,
  wait: (ms: number) => Promise<void> = sleep,
): Promise<T> {
  const headers = { "Idempotency-Key": crypto.randomUUID() }
  for (let attempt = 1; ; attempt++) {
    try {
      return await send(headers)
    } catch (err) {
      if (attempt >= ATTEMPTS || !retryable(err)) throw err
      await wait(BACKOFF_MS * 2 ** (attempt - 1))
    }
  }
}
