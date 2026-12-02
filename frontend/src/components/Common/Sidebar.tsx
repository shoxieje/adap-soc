import { Link } from "@tanstack/react-router"
import { Menu } from "lucide-react"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet"

import useAuth from "@/hooks/useAuth"
import { isAdmin, MOCK } from "@/lib/role"
import { ThemeMenu } from "./ThemeMenu"
import { UserMenu } from "./UserMenu"
import { Wordmark } from "./Wordmark"

type StaffRoute =
  | "/overview"
  | "/log"
  | "/users"
  | "/dashboard"
  | "/accounts"
  | "/transactions"
  | "/network"
  | "/copilot"
  | "/model"
  | "/rules"
  | "/pipeline"
  | "/admin"

interface NavGroup {
  label: string
  items: { to: StaffRoute; label: string }[]
}

function useNavGroups(): NavGroup[] {
  const { user } = useAuth()
  return [
    {
      label: "Theo dõi",
      items: [
        { to: "/overview", label: "Tổng quan" },
        { to: "/log", label: "Nhật ký" },
        { to: "/users", label: "Người dùng" },
      ],
    },
    {
      label: "Xử lý",
      items: [
        { to: "/dashboard", label: "Mở tài khoản" },
        { to: "/network", label: "Rửa tiền" },
        { to: "/copilot", label: "Trợ lý AML" },
      ],
    },
    {
      label: "Dữ liệu",
      items: [
        { to: "/accounts", label: "Tài khoản" },
        // Transactions have no API yet: mock only.
        ...(MOCK ? [{ to: "/transactions", label: "Giao dịch" } as const] : []),
      ],
    },
    {
      label: "Hệ thống",
      items: [
        { to: "/model", label: "Mô hình" },
        { to: "/rules", label: "Quy chuẩn AML" },
        ...(isAdmin(user)
          ? ([
              { to: "/pipeline", label: "Vận hành" },
              { to: "/admin", label: "Nhân viên" },
            ] as const)
          : []),
      ],
    },
  ]
}

function SidebarBody({ onNavigate }: { onNavigate?: () => void }) {
  const groups = useNavGroups()
  return (
    <>
      <nav
        aria-label="Điều hướng nhân viên"
        className="flex flex-1 flex-col gap-4 overflow-y-auto px-2 py-3 text-[13px]"
      >
        {groups.map((g) => (
          <div key={g.label} className="flex flex-col gap-0.5">
            <span className="px-2 pb-0.5 text-[11px] text-muted-foreground">
              {g.label}
            </span>
            {g.items.map((item) => (
              <Link
                key={item.to}
                to={item.to}
                onClick={onNavigate}
                className="rounded-md px-2 py-1 text-foreground/80 transition-colors hover:bg-muted hover:text-foreground"
                activeProps={{
                  className: "bg-muted text-foreground font-medium",
                }}
              >
                {item.label}
              </Link>
            ))}
          </div>
        ))}
      </nav>
      <div className="flex shrink-0 items-center justify-between border-t px-3 py-2">
        <ThemeMenu />
        <UserMenu />
      </div>
    </>
  )
}

/** The staff navigation: a fixed column from 768px, a menu sheet below it. */
export function Sidebar() {
  const [open, setOpen] = useState(false)
  return (
    <>
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-48 flex-col border-r bg-background md:flex">
        <div className="flex h-12 shrink-0 items-center border-b px-4">
          <Wordmark className="text-[13px] whitespace-nowrap" />
        </div>
        <SidebarBody />
      </aside>
      <header className="sticky top-0 z-20 flex h-12 items-center gap-2 border-b bg-background px-2 md:hidden">
        <Button
          variant="ghost"
          size="icon"
          aria-label="Mở menu"
          onClick={() => setOpen(true)}
        >
          <Menu className="size-4" />
        </Button>
        <Wordmark className="text-[13px] whitespace-nowrap" />
      </header>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent side="left" className="flex w-60 flex-col gap-0 p-0">
          <div className="flex h-12 shrink-0 items-center border-b px-4">
            <SheetTitle className="text-[13px] font-normal">
              <Wordmark className="text-[13px] whitespace-nowrap" />
            </SheetTitle>
          </div>
          <SidebarBody onNavigate={() => setOpen(false)} />
        </SheetContent>
      </Sheet>
    </>
  )
}
