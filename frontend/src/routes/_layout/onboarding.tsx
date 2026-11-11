import { createFileRoute } from "@tanstack/react-router"

import { Wizard } from "@/components/Onboarding/Wizard"
import { requireRole } from "@/lib/role"

export const Route = createFileRoute("/_layout/onboarding")({
  component: Wizard,
  beforeLoad: requireRole("applicant"),
  head: () => ({ meta: [{ title: "Verify your identity - Agentic eKYC" }] }),
})
