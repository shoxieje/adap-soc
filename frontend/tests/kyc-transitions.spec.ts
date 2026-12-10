import { expect, type Page, test } from "@playwright/test"

const APPLICANT = {
  id: "synthetic-applicant",
  email: "sample@example.com",
  full_name: "Synthetic Applicant",
  role: "applicant",
  is_active: true,
}
const PASSWORD = "Synthetic-password1"
const SAMPLE_IMAGE = Buffer.from(
  "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7",
  "base64",
)

test.use({ storageState: { cookies: [], origins: [] } })

test.beforeEach(async ({ page }) => {
  let status = "collecting"
  await page.route("**/api/v1/**", async (route) => {
    const { pathname } = new URL(route.request().url())
    const method = route.request().method()
    switch (pathname) {
      case "/api/v1/users/signup":
        return route.fulfill({ json: APPLICANT })
      case "/api/v1/login/access-token":
        return route.fulfill({
          json: {
            access_token: "test.eyJzdWIiOiJzeW50aGV0aWMifQ.test",
            token_type: "bearer",
          },
        })
      case "/api/v1/users/me":
        // Leave the previous route visible while the next route's guard runs.
        await new Promise((resolve) => setTimeout(resolve, 300))
        return route.fulfill({ json: APPLICANT })
      case "/api/v1/me/account":
        await new Promise((resolve) => setTimeout(resolve, 350))
        return route.fulfill({
          json:
            status === "approved"
              ? {
                  id: "synthetic-account",
                  holder: APPLICANT.full_name,
                  status: "active",
                  opened_at: new Date().toISOString(),
                }
              : null,
        })
      case "/api/v1/me/transactions":
        await new Promise((resolve) => setTimeout(resolve, 450))
        return route.fulfill({ json: [] })
      case "/api/v1/demo/samples":
        return route.fulfill({
          json: [{ id: "valid", label: "Hồ sơ hợp lệ", hint: "Synthetic" }],
        })
      case "/api/v1/demo/samples/valid/card/front":
      case "/api/v1/demo/samples/valid/card/back":
      case "/api/v1/demo/samples/valid/face/0":
        return method === "POST"
          ? route.fulfill({
              json: { capture_id: pathname, admission: { action: "ready" } },
            })
          : route.fulfill({ contentType: "image/gif", body: SAMPLE_IMAGE })
      case "/api/v1/demo/samples/valid/face":
        return route.fulfill({
          json:
            method === "POST"
              ? { capture_id: "synthetic-face" }
              : { frames: 1 },
        })
      case "/api/v1/onboarding/sessions":
        status = "submitted"
        return route.fulfill({ json: { case_id: "sample-case", status } })
      case "/api/v1/onboarding/sessions/sample-case": {
        const response = route.fulfill({
          json: { case_id: "sample-case", status },
        })
        status = "approved"
        return response
      }
      default:
        throw new Error(`Unexpected test API request ${method} ${pathname}`)
    }
  })
})

async function openSignup(page: Page) {
  await page.goto("/signup?app=applicant")
  await page.getByTestId("full-name-input").fill(APPLICANT.full_name)
  await page.getByTestId("email-input").fill(APPLICANT.email)
  await page.getByTestId("password-input").fill(PASSWORD)
  await page.getByTestId("confirm-password-input").fill(PASSWORD)
  await page.getByTestId("terms-checkbox").click()
}

async function watchScreens(page: Page) {
  return page.evaluateHandle(() => {
    const screens: string[] = []
    const record = () => {
      const heading = document.querySelector("h1")?.textContent
      const inPhone = !!document.querySelector("[style*='--phone-scale']")
      const loading = !!document.querySelector("[data-slot='skeleton']")
      const bank = document.body.textContent?.includes("Tài khoản thanh toán")
      let screen = heading ?? ""
      if (heading === "Mở tài khoản" && inPhone) screen = "signup inside phone"
      else if (loading)
        screen = bank ? "bank with loading placeholders" : "home loading"
      else if (bank) screen = "bank ready"
      if (screen && screens[screens.length - 1] !== screen) screens.push(screen)
    }
    const observer = new MutationObserver(record)
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
    })
    record()
    return screens
  })
}

test("signup transitions straight from the form to the first KYC screen", async ({
  page,
}) => {
  await openSignup(page)
  const screens = await watchScreens(page)

  await page.getByRole("button", { name: "Tiếp tục" }).click()
  await expect(
    page.getByRole("heading", { name: "Xác minh danh tính" }),
  ).toBeVisible()
  await expect(page).toHaveURL(/\/home$/)
  expect(await screens.jsonValue()).toEqual([
    "Mở tài khoản",
    "Xác minh danh tính",
  ])
})

test("an approved example transitions straight from checking to a ready bank screen", async ({
  page,
}) => {
  await openSignup(page)
  await page.getByRole("button", { name: "Tiếp tục" }).click()
  await page.getByRole("button", { name: "Dùng hồ sơ mẫu" }).click()
  await page.getByRole("button", { name: /Hồ sơ hợp lệ/ }).click()
  await expect(page.getByAltText("Ảnh mẫu căn cước")).toBeVisible()
  await page.getByRole("button", { name: "Chụp", exact: true }).click()
  await expect(
    page.getByText("Mặt sau căn cước", { exact: true }),
  ).toBeVisible()
  await page.getByRole("button", { name: "Chụp", exact: true }).click()

  const screens = await watchScreens(page)
  await page.getByRole("button", { name: "Quay video" }).click()
  await expect(
    page.getByText("Chưa có giao dịch.", { exact: true }),
  ).toBeVisible()
  await expect(page).toHaveURL(/\/home$/)
  expect(await screens.jsonValue()).toEqual([
    "Đang kiểm tra hồ sơ",
    "bank ready",
  ])
})
