import { createFileRoute, Outlet } from "@tanstack/react-router"

import { requireApp } from "@/lib/role"

// Mở tài khoản: the queue (index) and a case (its own full-width page).
export const Route = createFileRoute("/_layout/dashboard")({
  component: Outlet,
  beforeLoad: requireApp("staff"),
})
