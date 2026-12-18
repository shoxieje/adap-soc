import { redirect } from "@tanstack/react-router"

import { type UserPublic, UsersService } from "@/client"
import { t } from "@/lib/i18n"

/**
 * One host, two apps (D-037): the applicant app (sign-up, onboarding) and the staff app (review
 * queue, users). The tab picks the app: the login page's switch links to `?app=staff` or
 * `?app=applicant`, kept for the tab in sessionStorage; a fresh tab opens the app last chosen.
 * Each app keeps its own login, so a staff tab and an applicant tab stay logged in side by side.
 * The choice grants nothing: a login from the other app is refused, and the backend checks the
 * role on every staff endpoint.
 */
export type App = "applicant" | "staff"

export const MOCK = import.meta.env.VITE_MOCK_API === "1"
const TAB_APP = "ekyc_app"
const LAST_APP = "ekyc_last_app"

function isApp(value: string | null): value is App {
  return value === "applicant" || value === "staff"
}

function pickApp(): App {
  const asked = new URLSearchParams(window.location.search).get("app")
  if (isApp(asked)) localStorage.setItem(LAST_APP, asked)
  const tab = sessionStorage.getItem(TAB_APP)
  const last = localStorage.getItem(LAST_APP)
  const app = isApp(asked)
    ? asked
    : isApp(tab)
      ? tab
      : isApp(last)
        ? last
        : "applicant"
  sessionStorage.setItem(TAB_APP, app)
  return app
}

export const APP: App = pickApp()

/** Where this app keeps its login. */
export const tokenKey = (app: App) => `ekyc_token_${app}`
export const TOKEN = tokenKey(APP)

export const HOME = APP === "staff" ? "/overview" : "/home"

/** Whether this account may use this app. */
export function belongsHere(user: UserPublic): boolean {
  return APP === "staff"
    ? user.role === "reviewer"
    : (user.role ?? "applicant") === "applicant"
}

/** What a login from the other app is told. */
export const WRONG_APP_MESSAGE =
  APP === "staff" ? t("role.wrong_app_staff") : t("role.wrong_app_applicant")

export const wrongAppMessage = () =>
  APP === "staff" ? t("role.wrong_app_staff") : t("role.wrong_app_applicant")

// The signed-in user, asked once per token and page load: route guards run on every
// navigation, and waiting for /users/me each time held every page blank for a round trip.
let me: { token: string; user: Promise<UserPublic | null> } | null = null
function currentUser() {
  const token = localStorage.getItem(TOKEN)
  if (token === null) return Promise.resolve(null)
  if (me?.token !== token) {
    const user = UsersService.readUserMe()
      .then((r) => r.data ?? null)
      .catch(() => null)
    me = { token, user }
    // A failed answer is not kept: the next navigation asks again.
    void user.then((u) => {
      if (u === null && me?.user === user) me = null
    })
  }
  return me.user
}

/** A route `beforeLoad` guard: the route exists only in the given app; elsewhere, home. */
export function requireApp(app: App) {
  return async () => {
    if (APP !== app) throw redirect({ to: HOME })
  }
}

/**
 * A route `beforeLoad` guard for every logged-in page: a session from the other app (an old
 * token, or a role changed by an admin, seen at the next page load) is ended and sent to this
 * app's login.
 */
export async function requireAccount() {
  if (localStorage.getItem(TOKEN) === null) throw redirect({ to: "/login" })
  // An expired or foreign token (say, one left from the real backend when the mock runs on
  // the same localhost) answers 401: treat it as logged out, not as a crash.
  const data = await currentUser()
  if (!data || !belongsHere(data)) {
    localStorage.removeItem(TOKEN)
    throw redirect({ to: "/login" })
  }
}
