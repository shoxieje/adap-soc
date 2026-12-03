import { createFileRoute, Outlet } from "@tanstack/react-router"

import { SectionTabs, StaffNav } from "@/components/Common/StaffNav"
import { TopBar } from "@/components/Common/TopBar"
import { APP, requireAccount } from "@/lib/role"

export const Route = createFileRoute("/_layout")({
  component: Layout,
  beforeLoad: requireAccount,
})

function Layout() {
  if (APP === "staff") {
    return (
      <div className="min-h-svh bg-background">
        <StaffNav />
        <main className="mx-auto w-full max-w-[1440px] px-4 py-5 md:px-6">
          <SectionTabs />
          <Outlet />
        </main>
      </div>
    )
  }

  return (
    <div className="flex min-h-svh flex-col bg-background">
      <TopBar />
      <main className="mx-auto w-full max-w-screen-2xl flex-1 px-4 py-8 sm:px-6">
        <Outlet />
      </main>
    </div>
  )
}
