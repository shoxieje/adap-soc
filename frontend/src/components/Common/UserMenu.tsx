import { Link } from "@tanstack/react-router"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import useAuth from "@/hooks/useAuth"
import { APP } from "@/lib/role"
import { cn } from "@/lib/utils"
import { getInitials } from "@/utils"
import { useStaffTour } from "./Tour"

/** The person's initials; a tap opens their name, settings, the tour (staff) and log out. */
export function UserMenu({ className }: { className?: string }) {
  const { user, logout } = useAuth()
  const startTour = useStaffTour()
  if (!user) return null
  const name = user.full_name || user.email

  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="Tài khoản"
          data-testid="user-menu"
          data-tour="user-menu"
          className={cn(
            "rounded-full border bg-card text-xs font-medium text-foreground hover:bg-accent",
            className,
          )}
        >
          {getInitials(name)}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="min-w-56">
        <DropdownMenuLabel className="flex flex-col font-normal">
          <span className="truncate font-medium">{name}</span>
          <span className="truncate text-xs text-muted-foreground">
            {user.email}
          </span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild>
          <Link to="/settings">Cài đặt</Link>
        </DropdownMenuItem>
        {APP === "staff" && (
          <DropdownMenuItem onClick={() => void startTour()}>
            Hướng dẫn sử dụng
          </DropdownMenuItem>
        )}
        <DropdownMenuItem onClick={logout}>Đăng xuất</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
