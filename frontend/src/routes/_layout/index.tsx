import { createFileRoute, redirect } from "@tanstack/react-router"

import { HOME } from "@/lib/role"

// "/" has no page of its own: each app lands on its home page.
export const Route = createFileRoute("/_layout/")({
  beforeLoad: () => {
    throw redirect({ to: HOME })
  },
})
