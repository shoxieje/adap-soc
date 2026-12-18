import { createFileRoute } from "@tanstack/react-router"

import { Wizard } from "@/components/Onboarding/Wizard"
import { tx } from "@/lib/i18n"
import { requireAccount, requireApp } from "@/lib/role"

// Full bleed: outside `_layout`, so no top bar. Its own account check, as `_layout` does.
export const Route = createFileRoute("/onboarding")({
  component: Wizard,
  beforeLoad: async () => {
    await requireApp("applicant")()
    await requireAccount()
  },
  head: () => ({
    meta: [
      {
        title: tx(
          "Identity verification · Adap SOC",
          "Xác minh danh tính · Adap SOC",
        ),
      },
    ],
  }),
})
