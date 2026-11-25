import { Link } from "@tanstack/react-router"

import useAuth from "@/hooks/useAuth"
import { APP, isAdmin, MOCK } from "@/lib/role"
import { ThemeMenu } from "./ThemeMenu"
import { UserMenu } from "./UserMenu"
import { Wordmark } from "./Wordmark"

type NavItem = {
  to:
    | "/home"
    | "/dashboard"
    | "/live"
    | "/accounts"
    | "/transactions"
    | "/network"
    | "/log"
    | "/model"
    | "/admin"
  label: string
}

export function TopBar() {
  const { user } = useAuth()
  const nav: NavItem[] =
    APP === "applicant"
      ? []
      : [
          { to: "/dashboard", label: "Hàng chờ" },
          { to: "/live", label: "Trực tiếp" },
          { to: "/accounts", label: "Tài khoản" },
          { to: "/model", label: "Mô hình" },
          // Transactions, the network and the log have no API yet: mock only.
          ...(MOCK
            ? ([
                { to: "/transactions", label: "Giao dịch" },
                { to: "/network", label: "Mạng lưới" },
                { to: "/log", label: "Nhật ký" },
              ] as const)
            : []),
          ...(isAdmin(user)
            ? [{ to: "/admin", label: "Nhân viên" } as const]
            : []),
        ]

  return (
    <header className="sticky top-0 z-20 border-b bg-background/90 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-screen-2xl items-center gap-6 px-4 sm:px-6">
        <Wordmark staff={APP === "staff"} />
        <nav className="flex items-center gap-1 text-sm">
          {nav.map((item) => (
            <Link
              key={item.to}
              to={item.to}
              className="rounded-md px-2.5 py-1.5 text-muted-foreground transition-colors hover:text-foreground"
              activeProps={{ className: "text-foreground font-medium" }}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-1">
          <ThemeMenu />
          <UserMenu />
        </div>
      </div>
    </header>
  )
}
