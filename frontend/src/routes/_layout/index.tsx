import { createFileRoute, redirect } from "@tanstack/react-router"

import { currentRole, HOME } from "@/lib/role"

// "/" has no page of its own: each role lands on its home page.
export const Route = createFileRoute("/_layout/")({
  beforeLoad: async () => {
    throw redirect({ to: HOME[await currentRole()] })
  },
})
