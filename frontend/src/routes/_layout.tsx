import {
  createFileRoute,
  Link,
  Outlet,
  useLocation,
} from "@tanstack/react-router"
import { ChevronLeft } from "lucide-react"

import { SectionTabs, StaffNav } from "@/components/Common/StaffNav"
import { useFirstVisitTour } from "@/components/Common/Tour"
import { Button } from "@/components/ui/button"
import { useI18n } from "@/lib/i18n"
import { APP, requireAccount } from "@/lib/role"

export const Route = createFileRoute("/_layout")({
  component: Layout,
  beforeLoad: requireAccount,
})

function Layout() {
  return APP === "staff" ? <StaffLayout /> : <ApplicantLayout />
}

function StaffLayout() {
  useFirstVisitTour()
  return (
    // The staff pages sit on a faintly grey canvas, so the white cards on it read as surfaces.
    <div className="min-h-svh bg-background [--background:var(--canvas)]">
      <StaffNav />
      <main className="mx-auto w-full max-w-[1440px] px-4 py-5 [--staff-top:calc(3.25rem+1px)] [--section-tabs:2.5rem] md:px-6">
        <SectionTabs />
        <Outlet />
      </main>
    </div>
  )
}

/** The applicant's pages, inside the phone (PhoneFrame). Home draws its own header and tab bar;
 * any other page (settings) gets a way back to it. */
function ApplicantLayout() {
  const { tx } = useI18n()
  const onHome = useLocation({ select: (l) => l.pathname === "/home" })
  if (onHome) return <Outlet />
  return (
    <div className="flex min-h-(--screen-h) flex-col bg-background pb-(--safe-bottom)">
      <header className="sticky top-0 z-20 bg-background/95 pt-(--safe-top) backdrop-blur">
        <div className="flex h-12 items-center px-2">
          <Button variant="ghost" size="sm" asChild>
            <Link to="/home">
              <ChevronLeft className="size-5" /> {tx("Home", "Trang chủ")}
            </Link>
          </Button>
        </div>
      </header>
      <main className="flex-1 px-4 pt-2 pb-8">
        <Outlet />
      </main>
    </div>
  )
}
