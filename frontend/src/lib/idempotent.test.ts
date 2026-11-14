/// <reference types="bun" />
import { describe, expect, test } from "bun:test"
import { AxiosError, AxiosHeaders } from "axios"

import { sendOnce } from "./idempotent"

const config = { headers: new AxiosHeaders() }
const network = () => new AxiosError("Network Error", "ERR_NETWORK", config)
function answer(status: number, code?: string) {
  return new AxiosError(String(status), "ERR_BAD_RESPONSE", config, null, {
    status,
    statusText: "",
    headers: {},
    config,
    data: code ? { detail: { code } } : {},
  })
}
const noWait = async () => {}

/** A send that fails with each error in turn, then answers "ok"; records the keys it got. */
function flaky(errors: AxiosError[]) {
  const keys: string[] = []
  const send = async (headers: { "Idempotency-Key": string }) => {
    keys.push(headers["Idempotency-Key"])
    const e = errors.shift()
    if (e) throw e
    return "ok"
  }
  return { keys, send }
}

describe("sendOnce", () => {
  test("a lost answer is retried with the same key", async () => {
    const f = flaky([network(), answer(503)])
    expect(await sendOnce(f.send, noWait)).toBe("ok")
    expect(f.keys.length).toBe(3)
    expect(new Set(f.keys).size).toBe(1)
  })

  test("a call still running on the server is waited for", async () => {
    const f = flaky([answer(409, "IDEMPOTENCY_IN_PROGRESS")])
    expect(await sendOnce(f.send, noWait)).toBe("ok")
    expect(f.keys.length).toBe(2)
  })

  test("an answer from the server is final", async () => {
    const f = flaky([answer(422, "CLIP_GAP")])
    await expect(sendOnce(f.send, noWait)).rejects.toBeInstanceOf(AxiosError)
    expect(f.keys.length).toBe(1)
  })

  test("gives up after three tries", async () => {
    const f = flaky([network(), network(), network(), network()])
    await expect(sendOnce(f.send, noWait)).rejects.toBeInstanceOf(AxiosError)
    expect(f.keys.length).toBe(3)
  })

  test("each intent gets its own key", async () => {
    const a = flaky([])
    const b = flaky([])
    await sendOnce(a.send, noWait)
    await sendOnce(b.send, noWait)
    expect(a.keys[0]).not.toBe(b.keys[0])
  })
})
