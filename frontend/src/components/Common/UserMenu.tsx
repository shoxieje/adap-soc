import { Link } from "@tanstack/react-router"
import { Globe } from "lucide-react"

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
import { useI18n } from "@/lib/i18n"
import { APP } from "@/lib/role"
import { cn } from "@/lib/utils"
import { getInitials } from "@/utils"
import { useStaffTour } from "./Tour"

/** The person's initials; a tap opens their name, settings, language, the tour (staff) and log out. */
export function UserMenu({ className }: { className?: string }) {
  const { user, logout } = useAuth()
  const { locale, setLocale, t } = useI18n()
  const startTour = useStaffTour()
  if (!user) return null
  const name = user.full_name || user.email
  const nextLocale = locale === "en" ? "vi" : "en"

  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={t("menu.account")}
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
          <Link to="/settings">{t("menu.settings")}</Link>
        </DropdownMenuItem>
        {APP === "staff" && (
          <DropdownMenuItem onClick={startTour}>
            {t("menu.guide")}
          </DropdownMenuItem>
        )}
        <DropdownMenuItem onClick={() => setLocale(nextLocale)}>
          <Globe
            className="size-3.5 text-muted-foreground"
            strokeWidth={1.75}
          />
          <span>{t("menu.language")}</span>
          <span className="ml-auto text-xs text-muted-foreground">
            {locale === "en" ? "English" : "Tiếng Việt"}
          </span>
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={logout}>{t("menu.logout")}</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
