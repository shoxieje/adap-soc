import { redirect } from "@tanstack/react-router"
import { useSyncExternalStore } from "react"

import { type UserPublic, UsersService } from "@/client"
import useAuth from "@/hooks/useAuth"

export type Role = "applicant" | "reviewer" | "admin"
export const ROLES: Role[] = ["applicant", "reviewer", "admin"]

export const HOME = {
  applicant: "/onboarding",
  reviewer: "/dashboard",
  admin: "/admin",
} as const satisfies Record<Role, string>

// PLACEHOLDER until the backend user has a role (Lead, W1): superuser = admin, everyone else =
// applicant, so no account can be a reviewer yet. The backend must check the role on every
// endpoint too; these frontend guards only decide what is shown.
function roleOf(user: UserPublic): Role {
  return user.is_superuser ? "admin" : "applicant"
}

// Dev-only role override, set from the sidebar switcher. `import.meta.env.DEV` is false in
// `bun run build`, so the deployed app ignores it.
const DEV_ROLE_KEY = "dev_role"
const DEV_ROLE_EVENT = "dev-role-change"

function readDevRole(): Role | null {
  if (!import.meta.env.DEV) return null
  const value = localStorage.getItem(DEV_ROLE_KEY)
  return ROLES.find((r) => r === value) ?? null
}

export function setDevRole(role: Role | null) {
  if (!import.meta.env.DEV) return
  if (role) localStorage.setItem(DEV_ROLE_KEY, role)
  else localStorage.removeItem(DEV_ROLE_KEY)
  window.dispatchEvent(new Event(DEV_ROLE_EVENT))
}

function subscribe(onChange: () => void) {
  window.addEventListener(DEV_ROLE_EVENT, onChange)
  return () => window.removeEventListener(DEV_ROLE_EVENT, onChange)
}

export function useDevRole(): Role | null {
  return useSyncExternalStore(subscribe, readDevRole)
}

export function useRole(): Role | undefined {
  const { user } = useAuth()
  const devRole = useDevRole()
  return devRole ?? (user ? roleOf(user) : undefined)
}

export async function currentRole(): Promise<Role> {
  const devRole = readDevRole()
  if (devRole) return devRole
  const { data } = await UsersService.readUserMe()
  return roleOf(data)
}

/** A route `beforeLoad` guard: other roles go to their own home page. */
export function requireRole(...allowed: Role[]) {
  return async () => {
    const role = await currentRole()
    if (!allowed.includes(role)) throw redirect({ to: HOME[role] })
  }
}
