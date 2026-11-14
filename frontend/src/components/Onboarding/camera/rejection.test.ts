/// <reference types="bun" />
import { describe, expect, test } from "bun:test"
import { AxiosError, AxiosHeaders } from "axios"

import { deviceProblem } from "./rejection"

function rejected(code: string): AxiosError {
  const config = { headers: new AxiosHeaders() }
  return new AxiosError("422", "ERR_BAD_REQUEST", config, null, {
    status: 422,
    statusText: "Unprocessable Entity",
    headers: {},
    config,
    data: { detail: { code } },
  })
}

describe("deviceProblem", () => {
  test("rejections a retry on this device cannot fix are final", () => {
    for (const code of ["CLIP_RESOLUTION", "CLIP_CODEC", "IMAGE_TOO_SMALL"])
      expect(deviceProblem(rejected(code))).not.toBeNull()
  })

  test("a rejection a retry can fix is not", () => {
    for (const code of ["CLIP_GAP", "CLIP_TOO_LONG", "CLIP_DECODE"])
      expect(deviceProblem(rejected(code))).toBeNull()
    expect(deviceProblem(new Error("network"))).toBeNull()
  })
})
