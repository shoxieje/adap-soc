import { createFileRoute } from "@tanstack/react-router"

import { Landing } from "@/components/Landing/Landing"
import { tx } from "@/lib/i18n"

// The public front page: what the product does, and the way into each app.
export const Route = createFileRoute("/")({
  component: Landing,
  head: () => ({
    meta: [
      {
        title: tx(
          "Adap SOC · Identity verification & AML",
          "Adap SOC · Mở tài khoản, chống rửa tiền",
        ),
      },
    ],
  }),
})
