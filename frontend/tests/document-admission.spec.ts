import { expect, test } from "@playwright/test"

for (const action of ["unsupported", "uncertain", "unavailable"] as const) {
  test(`${action} stays at admission and offers the correct recovery`, async ({
    page,
  }) => {
    await page.addInitScript(() => {
      const token = `header.${btoa(JSON.stringify({ sub: "synthetic-user" }))}.signature`
      localStorage.setItem("access_token", token)
      localStorage.setItem(
        "onboarding-draft:synthetic-user",
        JSON.stringify({ sample: "ok" }),
      )
    })
    const submissions: Record<string, unknown>[] = []
    const captures: string[] = []
    await page.route("**/api/v1/**", async (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      const json = (body: unknown) => route.fulfill({ json: body })
      if (path.endsWith("/me/account")) return json(null)
      if (path.endsWith("/users/me"))
        return json({
          id: "synthetic-user",
          role: "applicant",
          email: "specimen@example.com",
          is_active: true,
          is_superuser: false,
        })
      if (
        path.endsWith("/demo/samples/ok/card/front") &&
        request.method() === "GET"
      )
        return route.fulfill({
          contentType: "image/png",
          body: Buffer.from(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aP2sAAAAASUVORK5CYII=",
            "base64",
          ),
        })
      if (
        path.endsWith("/demo/samples/ok/card/front") &&
        request.method() === "POST"
      ) {
        captures.push(path)
        return json({
          capture_id: "synthetic-front",
          kind: "card_front",
          admission: {
            action,
            code:
              action === "unsupported"
                ? "DOCUMENT_UNSUPPORTED"
                : action === "uncertain"
                  ? "DOCUMENT_UNCERTAIN"
                  : "MODEL_MISSING",
            quality: {},
            document: {},
          },
        })
      }
      if (
        path.endsWith("/onboarding/sessions") &&
        request.method() === "POST"
      ) {
        submissions.push(request.postDataJSON())
        return json({
          case_id: "synthetic-case",
          status: "submitted",
          card_retakes: 0,
          message: "Đang kiểm tra",
        })
      }
      if (path.endsWith("/onboarding/sessions/synthetic-case"))
        return json({
          case_id: "synthetic-case",
          status: "in_review",
          card_retakes: 0,
          message: "Hồ sơ đang được xem xét.",
        })
      return route.fulfill({ status: 404, json: {} })
    })
    await page.goto("/onboarding")
    await page.getByRole("button", { name: "Chụp", exact: true }).click()
    await expect(
      page.getByText("Mặt trước căn cước", { exact: true }),
    ).toBeVisible()
    expect(captures).toHaveLength(1)
    await expect(
      page.getByRole("button", {
        name:
          action === "unsupported"
            ? "Dùng giấy tờ được hỗ trợ"
            : "Gửi nhân viên thẩm định",
      }),
    ).toBeVisible()
    await page.screenshot({
      path: `../data/generated/kyc-${action}-admission.png`,
      fullPage: true,
    })
    if (action === "unsupported") {
      await expect(
        page.getByRole("button", { name: "Dùng giấy tờ được hỗ trợ" }),
      ).toBeVisible()
      await expect(
        page.getByRole("button", { name: "Gửi nhân viên thẩm định" }),
      ).toHaveCount(0)
      expect(submissions).toHaveLength(0)
    } else {
      await page
        .getByRole("button", { name: "Gửi nhân viên thẩm định" })
        .click()
      await expect(
        page.getByRole("heading", { name: "Hồ sơ đang được xem xét" }),
      ).toBeVisible()
      expect(submissions).toEqual([
        { card_front: "synthetic-front", review_requested: true },
      ])
    }
    await page.screenshot({
      path: `../data/generated/kyc-${action}.png`,
      fullPage: true,
    })
  })
}

test("replacement captures survive polling and reuse the original selfie", async ({
  page,
}) => {
  await page.addInitScript(() => {
    localStorage.setItem(
      "access_token",
      `header.${btoa(JSON.stringify({ sub: "synthetic-user" }))}.signature`,
    )
    localStorage.setItem(
      "onboarding-draft:synthetic-user",
      JSON.stringify({
        sample: "ok",
        case_id: "synthetic-case",
        liveness_capture: "original-selfie",
      }),
    )
  })
  let submitted: unknown = null
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (path.endsWith("/users/me"))
      return route.fulfill({
        json: {
          id: "synthetic-user",
          role: "applicant",
          email: "specimen@example.com",
          is_active: true,
          is_superuser: false,
        },
      })
    if (path.endsWith("/me/account")) return route.fulfill({ json: null })
    if (path.endsWith("/onboarding/sessions/synthetic-case/card")) {
      submitted = request.postDataJSON()
      return route.fulfill({
        json: {
          case_id: "synthetic-case",
          status: "submitted",
          card_retakes: 1,
          message: "Đang kiểm tra",
        },
      })
    }
    if (path.endsWith("/onboarding/sessions/synthetic-case"))
      return route.fulfill({
        json: {
          case_id: "synthetic-case",
          status: submitted ? "in_review" : "retake",
          card_retakes: 1,
          message: "Vui lòng chụp lại",
        },
      })
    if (/\/demo\/samples\/ok\/card\/(front|back)$/.test(path)) {
      if (request.method() === "GET")
        return route.fulfill({
          contentType: "image/png",
          body: Buffer.from(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aP2sAAAAASUVORK5CYII=",
            "base64",
          ),
        })
      const side = path.endsWith("/front") ? "front" : "back"
      return route.fulfill({
        json: {
          capture_id: `replacement-${side}`,
          kind: `card_${side}`,
          admission: {
            action: "ready",
            code: "DOCUMENT_SUPPORTED",
            quality: {},
            document: {},
          },
        },
      })
    }
    return route.fulfill({ status: 404, json: {} })
  })
  await page.goto("/onboarding")
  await page.getByRole("button", { name: "Chụp", exact: true }).click()
  await expect(
    page.getByText("Mặt sau căn cước", { exact: true }),
  ).toBeVisible()
  await page.getByRole("button", { name: "Chụp", exact: true }).click()
  await expect(
    page.getByRole("heading", { name: "Hồ sơ đang được xem xét" }),
  ).toBeVisible()
  expect(submitted).toEqual({
    card_front: "replacement-front",
    card_back: "replacement-back",
  })
  const draft = await page.evaluate(() =>
    JSON.parse(localStorage.getItem("onboarding-draft:synthetic-user") ?? "{}"),
  )
  expect(draft.liveness_capture).toBe("original-selfie")
})
