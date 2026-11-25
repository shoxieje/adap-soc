import { expect, type Page } from "@playwright/test"

export async function signUpNewUser(
  page: Page,
  name: string,
  email: string,
  password: string,
) {
  await page.goto("/signup")

  await page.getByTestId("full-name-input").fill(name)
  await page.getByTestId("email-input").fill(email)
  await page.getByTestId("password-input").fill(password)
  await page.getByTestId("confirm-password-input").fill(password)
  await page.getByTestId("terms-checkbox").click()
  await page.getByRole("button", { name: "Tiếp tục" }).click()
  // Sign-up logs straight in; drop the session so the caller logs in itself.
  await page.waitForURL("/onboarding")
  await page.evaluate(() => localStorage.removeItem("access_token"))
  await page.goto("/login")
}

export async function logInUser(page: Page, email: string, password: string) {
  await page.goto("/login")

  await page.getByTestId("email-input").fill(email)
  await page.getByTestId("password-input").fill(password)
  await page.getByRole("button", { name: "Đăng nhập" }).click()
  await page.waitForURL("/home")
  await expect(
    page.getByRole("heading", { name: "Xác minh danh tính" }),
  ).toBeVisible()
}

export async function logOutUser(page: Page) {
  await page.getByTestId("user-menu").click()
  await page.getByRole("menuitem", { name: "Đăng xuất" }).click()
  await page.goto("/login")
}
