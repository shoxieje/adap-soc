import { describe, expect, test } from "bun:test"
import { AxiosError, type AxiosResponse } from "axios"

import { extractErrorMessage } from "./utils"

function makeAxiosError(detail: unknown): AxiosError {
  return new AxiosError(
    "Request failed with status code 409",
    "ERR_BAD_REQUEST",
    undefined,
    undefined,
    {
      data: { detail },
      status: 409,
      statusText: "Conflict",
      headers: {},
      config: {} as AxiosResponse["config"],
    },
  )
}

describe("extractErrorMessage", () => {
  test("formats LEGAL_HOLD structured error detail into readable message", () => {
    const msg = extractErrorMessage(makeAxiosError({ code: "LEGAL_HOLD" }))
    expect(msg).toContain("5-year AML")
  })

  test("formats SESSION_IN_PROGRESS structured error detail into readable message", () => {
    const msg = extractErrorMessage(
      makeAxiosError({ code: "SESSION_IN_PROGRESS" }),
    )
    expect(msg.toLowerCase()).toContain("processed")
  })

  test("preserves string and validation array details", () => {
    expect(extractErrorMessage(makeAxiosError("User not found"))).toBe(
      "User not found",
    )
    expect(
      extractErrorMessage(makeAxiosError([{ msg: "Field required" }])),
    ).toBe("Field required")
  })
})
