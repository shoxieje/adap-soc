import { useQuery } from "@tanstack/react-query"
import { Link, useNavigate, useRouterState } from "@tanstack/react-router"
import {
  Activity,
  ArrowLeftRight,
  BookText,
  Boxes,
  ChartColumn,
  Cpu,
  FlaskConical,
  Landmark,
  LayoutDashboard,
  type LucideIcon,
  Menu,
  MessageSquare,
  Network,
  ScrollText,
  Search,
  Server,
  ShieldCheck,
  ShieldEllipsis,
  Sparkles,
  UserCheck,
  UserCog,
  Users,
  Workflow,
} from "lucide-react"
import { useEffect, useMemo, useRef, useState } from "react"

import { getOpenCounts } from "@/api/ekyc"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog"
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet"
import { useI18n } from "@/lib/i18n"
import { MOCK } from "@/lib/role"
import { cn } from "@/lib/utils"
import { UserMenu } from "./UserMenu"
import { Wordmark } from "./Wordmark"

type StaffRoute =
  | "/overview"
  | "/ai-usage"
  | "/log"
  | "/ai-log"
  | "/users"
  | "/dashboard"
  | "/accounts"
  | "/transactions"
  | "/network"
  | "/assistant"
  | "/model"
  | "/registry"
  | "/evaluation"
  | "/guardrails"
  | "/system"
  | "/rules"
  | "/pipeline"
  | "/admin"

interface NavItem {
  to: StaffRoute
  label: string
  icon: LucideIcon
  count?: number
}

/** The open counts the menu shows: two numbers, not the queue itself. Under the "queue" key,
 * so whatever refreshes the queue after a decision refreshes these too. */
function useOpenCounts() {
  return useQuery({
    queryKey: ["queue", "open-counts"],
    queryFn: getOpenCounts,
  })
}

export interface Section {
  label: string
  icon: LucideIcon
  count?: number
  /** The section's pages, first one is where the top-bar item goes; one page = no tab row. */
  pages: NavItem[]
}

/** The staff app's sections, in order: the dashboard, the reviewer's work, then the models,
 * watching and admin. */
export function useSections(): Section[] {
  const { t } = useI18n()
  const counts = useOpenCounts().data
  const page = (to: StaffRoute, label: string, icon: LucideIcon): NavItem => ({
    to,
    label,
    icon,
  })
  return [
    {
      label: t("nav.overview"),
      icon: LayoutDashboard,
      pages: [page("/overview", t("nav.overview"), LayoutDashboard)],
    },
    {
      label: t("nav.onboarding"),
      icon: UserCheck,
      count: counts?.kyc,
      pages: [page("/dashboard", t("nav.onboarding"), UserCheck)],
    },
    {
      label: t("nav.aml"),
      icon: Network,
      count: counts?.aml,
      pages: [
        page("/network", t("nav.alerts"), Network),
        page("/accounts", t("nav.accounts"), Landmark),
        // Transactions have no API yet: mock only.
        ...(MOCK
          ? [page("/transactions", t("nav.transactions"), ArrowLeftRight)]
          : []),
        page("/rules", t("nav.aml_rules"), BookText),
      ],
    },
    {
      label: t("nav.aml_assistant"),
      icon: MessageSquare,
      pages: [page("/assistant", t("nav.aml_assistant"), MessageSquare)],
    },
    {
      label: t("nav.models"),
      icon: Cpu,
      pages: [
        page("/model", t("nav.aml_model"), Cpu),
        page("/registry", t("nav.model_catalog"), Boxes),
        page("/evaluation", t("nav.evaluation"), FlaskConical),
        page("/guardrails", t("nav.ai_safeguards"), ShieldEllipsis),
        page("/system", t("nav.system"), Server),
      ],
    },
    {
      label: t("nav.monitoring"),
      icon: Activity,
      pages: [
        page("/ai-usage", t("nav.ai_activity"), ChartColumn),
        page("/ai-log", t("nav.ai_log"), Sparkles),
        page("/log", t("nav.activity_log"), ScrollText),
        page("/users", t("nav.users"), Users),
      ],
    },
    {
      label: t("nav.admin"),
      icon: ShieldCheck,
      pages: [
        page("/pipeline", t("nav.operations"), Workflow),
        page("/admin", t("nav.staff"), UserCog),
      ],
    },
  ]
}

function useIsHere() {
  const path = useRouterState({ select: (s) => s.location.pathname })
  return (to: string) => path === to || path.startsWith(`${to}/`)
}

const tab =
  "relative inline-flex items-center gap-1.5 px-2.5 text-[13px] text-muted-foreground transition-colors hover:text-foreground"
/** The current section: dark text over a crimson underline on the bar's bottom edge. */
const tabHere =
  "font-medium text-foreground after:absolute after:inset-x-2.5 after:-bottom-px after:h-0.5 after:rounded-full after:bg-primary"

function Count({ n, here }: { n?: number; here: boolean }) {
  const { intlLocale } = useI18n()
  if (!n) return null
  return (
    <span
      className={cn(
        "min-w-4.5 rounded-full px-1.5 text-center text-[11px] leading-4.5 font-medium",
        here
          ? "bg-primary text-primary-foreground"
          : "bg-muted text-muted-foreground",
      )}
    >
      {n.toLocaleString(intlLocale)}
    </span>
  )
}

/** The current section's pages as a tab row under the top bar; nothing for one-page sections. */
export function SectionTabs() {
  const isHere = useIsHere()
  const section = useSections().find((s) => s.pages.some((p) => isHere(p.to)))
  if (!section || section.pages.length < 2) return null
  return (
    <nav
      aria-label={section.label}
      className={cn(
        "mb-5 flex items-center gap-4 overflow-x-auto border-b",
        isHere("/evaluation") &&
          "sticky top-(--staff-top) z-20 -mt-3.5 h-(--section-tabs) items-end bg-background [scrollbar-width:none]",
      )}
    >
      {section.pages.map((p) => (
        <Link
          key={p.to}
          to={p.to}
          className={cn(
            "-mb-px border-b-2 border-transparent pb-2 text-xs whitespace-nowrap text-muted-foreground transition-colors hover:text-foreground",
            isHere(p.to) && "border-primary font-medium text-foreground",
          )}
        >
          {p.label}
        </Link>
      ))}
    </nav>
  )
}

/** Vietnamese without tone marks, so "mo tai khoan" finds "Mở tài khoản". */
const fold = (s: string) =>
  s.normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/g, "d").toLowerCase()

/** ⌘K: type a page name, Enter to go. */
function CommandMenu({
  open,
  onOpenChange,
  items,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  items: (NavItem & { group: string })[]
}) {
  const { t } = useI18n()
  const navigate = useNavigate()
  const [q, setQ] = useState("")
  const [at, setAt] = useState(0)
  const list = useRef<HTMLUListElement>(null)
  const hits = useMemo(
    () => items.filter((i) => fold(`${i.label} ${i.group}`).includes(fold(q))),
    [items, q],
  )
  useEffect(() => {
    if (open) {
      setQ("")
      setAt(0)
    }
  }, [open])
  // The arrow keys move the highlight past the fold: keep it in view.
  useEffect(() => {
    list.current?.children[at]?.scrollIntoView({ block: "nearest" })
  }, [at])
  const go = (item?: NavItem) => {
    if (!item) return
    onOpenChange(false)
    navigate({ to: item.to })
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        showCloseButton={false}
        className="top-[20%] translate-y-0 gap-0 overflow-hidden p-0 sm:max-w-lg"
      >
        <DialogTitle className="sr-only">{t("nav.go_to_page")}</DialogTitle>
        <div className="flex items-center gap-2.5 border-b px-4">
          <Search className="size-4 text-muted-foreground" strokeWidth={1.75} />
          <input
            autoFocus
            value={q}
            onChange={(e) => {
              setQ(e.target.value)
              setAt(0)
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault()
                setAt((a) => Math.min(a + 1, hits.length - 1))
              } else if (e.key === "ArrowUp") {
                e.preventDefault()
                setAt((a) => Math.max(a - 1, 0))
              } else if (e.key === "Enter") {
                go(hits[at])
              }
            }}
            placeholder={t("nav.go_to_page_placeholder")}
            className="h-12 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
          />
        </div>
        {/* Ten whole 36px rows and the padding: the list never stops mid-row. */}
        <ul
          ref={list}
          className="max-h-[23.25rem] scroll-py-1.5 overflow-y-auto p-1.5"
        >
          {hits.map((item, i) => (
            <li key={item.to}>
              <button
                type="button"
                onMouseMove={() => setAt(i)}
                onClick={() => go(item)}
                className={cn(
                  "flex w-full items-center gap-3 rounded-md px-2.5 py-2 text-left text-sm",
                  i === at && "bg-accent",
                )}
              >
                <item.icon
                  className="size-4 text-muted-foreground"
                  strokeWidth={1.75}
                />
                {item.label}
                <span className="ml-auto text-xs text-muted-foreground">
                  {item.group}
                </span>
              </button>
            </li>
          ))}
          {hits.length === 0 && (
            <li className="px-2.5 py-6 text-center text-sm text-muted-foreground">
              {t("nav.no_pages_found")}
            </li>
          )}
        </ul>
      </DialogContent>
    </Dialog>
  )
}

/** The staff app's one bar: product, the sections, ⌘K, theme, account. A section's own pages
 * are tabs under it (`SectionTabs`), never in this bar. */
export function StaffNav() {
  const { t } = useI18n()
  const sections = useSections()
  // the bar's items wait for the counts, then come in together, so no badge pushes them along;
  // a second at most, so a stalled request never leaves the bar blank
  const pending = useOpenCounts().isPending
  const [waited, setWaited] = useState(false)
  useEffect(() => {
    const t = window.setTimeout(() => setWaited(true), 1000)
    return () => clearTimeout(t)
  }, [])
  const ready = !pending || waited
  const isHere = useIsHere()
  const [palette, setPalette] = useState(false)
  const [sheet, setSheet] = useState(false)
  const all = useMemo(
    () =>
      sections.flatMap((s) =>
        s.pages.map((p) => ({
          ...p,
          group: s.pages.length > 1 ? s.label : "",
        })),
      ),
    [sections],
  )
  const here = (s: Section) => s.pages.some((p) => isHere(p.to))

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === "k" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault()
        setPalette((o) => !o)
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [])

  return (
    <header className="sticky top-0 z-30 border-b bg-background/90 backdrop-blur-md [--mark-tile:var(--card)]">
      <div className="mx-auto flex h-13 w-full max-w-[1440px] items-center gap-1 px-4 md:px-6">
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={t("nav.open_menu")}
          className="md:hidden"
          onClick={() => setSheet(true)}
        >
          <Menu className="size-4" strokeWidth={1.75} />
        </Button>
        <Wordmark className="mr-6 text-sm whitespace-nowrap" />
        <nav
          aria-label={t("nav.staff_navigation")}
          className={cn(
            "hidden items-center gap-0.5 transition-opacity duration-300 md:flex",
            !ready && "opacity-0",
          )}
        >
          <div data-tour="nav-work" className="flex items-center gap-0.5">
            {sections.slice(0, 4).map((s) => (
              <Link
                key={s.label}
                to={s.pages[0].to}
                className={cn(tab, "h-13", here(s) && tabHere)}
              >
                {s.label}
                <Count n={s.count} here={here(s)} />
              </Link>
            ))}
          </div>
          <span aria-hidden className="mx-2 h-4 w-px bg-border" />
          <div data-tour="nav-ops" className="flex items-center gap-0.5">
            {sections.slice(4).map((s) => (
              <Link
                key={s.label}
                to={s.pages[0].to}
                className={cn(tab, "h-13", here(s) && tabHere)}
              >
                {s.label}
                <Count n={s.count} here={here(s)} />
              </Link>
            ))}
          </div>
        </nav>
        <div className="ml-auto flex items-center gap-1">
          {/* An icon and ⌘K until xl, where the full box fits beside the sections. */}
          <button
            type="button"
            data-tour="command-k"
            aria-label={t("nav.go_to_page")}
            onClick={() => setPalette(true)}
            className="flex h-8 items-center gap-2 rounded-md border bg-card px-2 text-[13px] text-muted-foreground transition-colors hover:border-foreground/20 hover:text-foreground xl:w-52 xl:px-2.5"
          >
            <Search className="size-3.5" strokeWidth={1.75} />
            <span className="hidden xl:inline">{t("nav.go_to_page")}</span>
            <kbd className="hidden font-mono text-[11px] md:inline xl:ml-auto">
              ⌘K
            </kbd>
          </button>
          <UserMenu />
        </div>
      </div>

      <CommandMenu open={palette} onOpenChange={setPalette} items={all} />

      <Sheet open={sheet} onOpenChange={setSheet}>
        <SheetContent
          side="left"
          className="flex w-64 flex-col gap-4 overflow-y-auto p-4"
        >
          <SheetTitle className="font-normal">
            <Wordmark asLink={false} className="text-sm" />
          </SheetTitle>
          {sections.map((s) => (
            <div key={s.label} className="flex flex-col gap-0.5">
              {s.pages.length > 1 && (
                <span className="px-2.5 pb-1 text-xs text-muted-foreground">
                  {s.label}
                </span>
              )}
              {s.pages.map((p) => (
                <Link
                  key={p.to}
                  to={p.to}
                  onClick={() => setSheet(false)}
                  className={cn(
                    tab,
                    "h-9 rounded-md",
                    isHere(p.to) && "font-medium text-foreground",
                  )}
                >
                  <p.icon className="size-4" strokeWidth={1.75} />
                  {p.label}
                  {s.pages.length === 1 && (
                    <Count n={s.count} here={isHere(p.to)} />
                  )}
                </Link>
              ))}
            </div>
          ))}
        </SheetContent>
      </Sheet>
    </header>
  )
}
