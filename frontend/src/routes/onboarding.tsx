import { createFileRoute, redirect } from "@tanstack/react-router"

import { Wizard } from "@/components/Onboarding/Wizard"
import { isLoggedIn } from "@/hooks/useAuth"
import { requireRole } from "@/lib/role"

// Full bleed: outside `_layout`, so no sidebar. Its own login check, as `_layout` does.
export const Route = createFileRoute("/onboarding")({
  component: Wizard,
  beforeLoad: async () => {
    if (!isLoggedIn()) throw redirect({ to: "/login" })
    await requireRole("applicant")()
  },
  head: () => ({ meta: [{ title: "Verify your identity - Agentic eKYC" }] }),
})
