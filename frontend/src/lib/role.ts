import { redirect } from "@tanstack/react-router"

import { type UserPublic, UsersService } from "@/client"

/**
 * One frontend, two apps, told apart by the host (D-037). The staff app (review queue, users)
 * is served on a host whose first label starts with "admin" (`admin.localhost` in dev,
 * `admin-<name>` when deployed); every other host is the applicant app. The backend checks the
 * role on every staff endpoint; the host only decides which screens load.
 */
export type App = "applicant" | "staff"

/** In mock mode one origin serves both apps, so the two tabs share the mock data: the app is
 * picked per tab (`?app=staff`, kept in sessionStorage) instead of by host. */
export const MOCK = import.meta.env.VITE_MOCK_API === "1"
const MOCK_TOKEN_PREFIX = "access_token:"

function pickApp(): App {
  if (window.location.hostname.split(".")[0].startsWith("admin")) return "staff"
  if (!MOCK) return "applicant"
  const asked = new URLSearchParams(window.location.search).get("app")
  if (asked === "staff" || asked === "applicant")
    sessionStorage.setItem("mock-app", asked)

  const remembered = sessionStorage.getItem("mock-app")
  // Rule and law citations open fresh tabs without the originating app selection.
  if (
    !remembered &&
    (/^\/laws\/[A-Z0-9_]+$/.test(window.location.pathname) ||
      window.location.pathname === "/rules") &&
    window.location.hash &&
    localStorage.getItem(`${MOCK_TOKEN_PREFIX}staff`)
  ) {
    sessionStorage.setItem("mock-app", "staff")
    return "staff"
  }
  return remembered === "staff" ? "staff" : "applicant"
}

export const APP: App = pickApp()

/** Where the login is kept. In mock mode each app keeps its own, so a staff tab and a customer
 * tab side by side stay logged in as two people. */
export const TOKEN = MOCK ? `${MOCK_TOKEN_PREFIX}${APP}` : "access_token"

export const HOME = APP === "staff" ? "/overview" : "/home"

/** Whether this account may use the app on this host. */
export function belongsHere(user: UserPublic): boolean {
  return APP === "staff"
    ? user.role === "reviewer"
    : (user.role ?? "applicant") === "applicant"
}

/** The staff app's host for this applicant host: `admin.localhost` in dev, `admin-<name>.<domain>`
 * when deployed (one level deep, so the domain's certificate covers it). */
function staffHost(): string {
  const [first, ...rest] = window.location.host.split(".")
  return rest.length === 0
    ? `admin.${first}`
    : [`admin-${first}`, ...rest].join(".")
}

/** What a login on the wrong host is told. */
export const WRONG_APP_MESSAGE =
  APP === "staff"
    ? "Đây không phải tài khoản nhân viên."
    : `Đây là tài khoản nhân viên. Đăng nhập ở ${window.location.protocol}//${staffHost()}`

export const isAdmin = (user: UserPublic | null | undefined) =>
  user?.role === "reviewer" && user.is_superuser === true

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

/**
 * A route `beforeLoad` guard: the route exists only in the given app, and, with `admin`, only
 * for admins. Anyone else goes to their home page.
 */
export function requireApp(app: App, { admin = false } = {}) {
  return async () => {
    if (APP !== app) throw redirect({ to: HOME })
    if (admin) {
      if (!isAdmin(await currentUser())) throw redirect({ to: HOME })
    }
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
