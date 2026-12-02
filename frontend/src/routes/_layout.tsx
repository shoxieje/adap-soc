import { createFileRoute, Outlet } from "@tanstack/react-router"

import { Sidebar } from "@/components/Common/Sidebar"
import { TopBar } from "@/components/Common/TopBar"
import { APP, requireAccount } from "@/lib/role"

export const Route = createFileRoute("/_layout")({
  component: Layout,
  beforeLoad: requireAccount,
})

function Layout() {
  if (APP === "staff") {
    return (
      <div className="min-h-svh md:pl-48">
        <Sidebar />
        <main className="mx-auto w-full max-w-screen-2xl px-4 py-6 md:px-6 md:py-8">
          <Outlet />
        </main>
      </div>
    )
  }

  return (
    <div className="flex min-h-svh flex-col">
      <TopBar />
      <main className="mx-auto w-full max-w-screen-2xl flex-1 px-4 py-8 sm:px-6">
        <Outlet />
      </main>
    </div>
  )
}
