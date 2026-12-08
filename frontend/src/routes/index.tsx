import { createFileRoute } from "@tanstack/react-router"

import { Landing } from "@/components/Landing/Landing"

// The public front page: what the product does, and the way into each app.
export const Route = createFileRoute("/")({
  component: Landing,
  head: () => ({
    meta: [{ title: "Adap SOC · Mở tài khoản, chống rửa tiền" }],
  }),
})
