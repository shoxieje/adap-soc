import { createFileRoute, Outlet } from "@tanstack/react-router"

import { TopBar } from "@/components/Common/TopBar"
import { requireAccount } from "@/lib/role"

export const Route = createFileRoute("/_layout")({
  component: Layout,
  beforeLoad: requireAccount,
})

function Layout() {
  return (
    <div className="flex min-h-svh flex-col">
      <TopBar />
      <main className="mx-auto w-full max-w-screen-2xl flex-1 px-4 py-8 sm:px-6">
        <Outlet />
      </main>
    </div>
  )
}
