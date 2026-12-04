import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Link, useNavigate } from "@tanstack/react-router"
import { MoreHorizontal, Pencil, Trash2 } from "lucide-react"
import { type FormEvent, useState } from "react"
import { toast } from "sonner"

import {
  deleteConversation,
  getConversation,
  listConversations,
  renameConversation,
} from "@/api/ekyc"
import type { ConversationSummary } from "@/client"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { LoadingButton } from "@/components/ui/loading-button"
import { Skeleton } from "@/components/ui/skeleton"
import { cn } from "@/lib/utils"
import { formatRelative, groupConversations } from "./conversationGroups"

export const CONVERSATIONS_KEY = ["copilot-conversations"] as const
const TITLE_MAX = 80
const HISTORY_SKELETONS = [
  { id: "h1", w: "w-4/5" },
  { id: "h2", w: "w-3/5" },
  { id: "h3", w: "w-11/12" },
  { id: "h4", w: "w-2/3" },
  { id: "h5", w: "w-3/4" },
]

/** The reviewer's stored conversations, grouped by age, with rename and delete. */
export function CopilotHistory({
  activeId,
  onOpen,
}: {
  activeId?: string
  /** Called when a conversation link is followed (closes the sheet on small screens). */
  onOpen?: () => void
}) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [renaming, setRenaming] = useState<ConversationSummary | null>(null)
  const [deleting, setDeleting] = useState<ConversationSummary | null>(null)
  const [title, setTitle] = useState("")

  const list = useQuery({
    queryKey: CONVERSATIONS_KEY,
    queryFn: listConversations,
  })

  const rename = useMutation({
    mutationFn: (c: { id: string; title: string }) =>
      renameConversation(c.id, c.title),
    onSuccess: () => setRenaming(null),
    onError: () => toast.error("Chưa đổi tên được. Vui lòng thử lại."),
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: CONVERSATIONS_KEY }),
  })

  const remove = useMutation({
    mutationFn: (id: string) => deleteConversation(id),
    onSuccess: (_, id) => {
      setDeleting(null)
      queryClient.removeQueries({ queryKey: ["copilot-conversation", id] })
      if (id === activeId) navigate({ to: "/copilot", search: {} })
    },
    onError: () => toast.error("Chưa xoá được. Vui lòng thử lại."),
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: CONVERSATIONS_KEY }),
  })

  const submitRename = (e: FormEvent) => {
    e.preventDefault()
    const next = title.trim()
    if (renaming && next) rename.mutate({ id: renaming.id, title: next })
  }

  const now = new Date()
  const groups = groupConversations(list.data?.conversations ?? [], now)
  const prefetch = (id: string) => {
    void queryClient.prefetchQuery({
      queryKey: ["copilot-conversation", id],
      queryFn: () => getConversation(id),
      staleTime: 10_000,
      gcTime: 30_000,
    })
  }

  return (
    <nav aria-label="Lịch sử trò chuyện" className="flex flex-col gap-4">
      {list.isPending && (
        <section className="flex flex-col gap-0.5">
          <div className="px-2 pb-1">
            <Skeleton className="h-3.5 w-14" />
          </div>
          <ul className="flex flex-col gap-0.5">
            {HISTORY_SKELETONS.map((row) => (
              <li
                key={row.id}
                className="flex flex-col gap-1.5 rounded-md py-1.5 pr-8 pl-2"
              >
                <Skeleton className={cn("h-4", row.w)} />
                <Skeleton className="h-3 w-14" />
              </li>
            ))}
          </ul>
        </section>
      )}
      {list.isError && (
        <p className="px-2 text-xs text-muted-foreground">
          <span>Chưa tải được lịch sử. </span>
          <button
            type="button"
            onClick={() => list.refetch()}
            className="text-primary underline underline-offset-4 hover:text-primary-hover"
          >
            Thử lại
          </button>
        </p>
      )}
      {list.isSuccess && groups.length === 0 && (
        <p className="px-2 text-xs text-muted-foreground">
          Chưa có cuộc trò chuyện nào.
        </p>
      )}
      {groups.map((group) => (
        <section key={group.label} className="flex flex-col gap-0.5">
          <h2 className="px-2 pb-1 text-xs text-muted-foreground">
            {group.label}
          </h2>
          <ul className="flex flex-col gap-0.5">
            {group.items.map((c) => {
              const active = c.id === activeId
              return (
                <li
                  key={c.id}
                  className={`group relative flex items-center rounded-md ${
                    active ? "bg-accent" : "hover:bg-accent/70"
                  }`}
                >
                  <Link
                    to="/copilot"
                    search={{ id: c.id }}
                    onClick={onOpen}
                    onMouseEnter={() => prefetch(c.id)}
                    onFocus={() => prefetch(c.id)}
                    aria-current={active ? "page" : undefined}
                    className="flex min-w-0 flex-1 flex-col gap-0.5 rounded-md py-1.5 pr-10 pl-2 focus-visible:outline-2 focus-visible:outline-ring"
                  >
                    <span
                      className={`truncate text-[13px] ${
                        active ? "text-foreground" : "text-foreground/85"
                      }`}
                    >
                      {c.title}
                    </span>
                    <span className="text-[11px] text-muted-foreground tabular-nums">
                      {formatRelative(c.updated_at, now)}
                    </span>
                  </Link>
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon-sm"
                        aria-label={`Tuỳ chọn: ${c.title}`}
                        className={`absolute right-1 text-muted-foreground data-[state=open]:opacity-100 focus-visible:opacity-100 ${
                          active
                            ? "opacity-100"
                            : "opacity-0 group-hover:opacity-100"
                        }`}
                      >
                        <MoreHorizontal />
                      </Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="end">
                      <DropdownMenuItem
                        onSelect={() => {
                          setTitle(c.title)
                          setRenaming(c)
                        }}
                      >
                        <Pencil />
                        Đổi tên
                      </DropdownMenuItem>
                      <DropdownMenuItem
                        variant="destructive"
                        onSelect={() => setDeleting(c)}
                      >
                        <Trash2 />
                        Xoá
                      </DropdownMenuItem>
                    </DropdownMenuContent>
                  </DropdownMenu>
                </li>
              )
            })}
          </ul>
        </section>
      ))}

      <Dialog
        open={renaming !== null}
        onOpenChange={(open) => !open && setRenaming(null)}
      >
        <DialogContent className="sm:max-w-md">
          <form onSubmit={submitRename} className="flex flex-col gap-4">
            <DialogHeader>
              <DialogTitle>Đổi tên cuộc trò chuyện</DialogTitle>
              <DialogDescription className="sr-only">
                Tên mới, tối đa {TITLE_MAX} ký tự.
              </DialogDescription>
            </DialogHeader>
            <Input
              aria-label="Tên cuộc trò chuyện"
              value={title}
              maxLength={TITLE_MAX}
              autoFocus
              onChange={(e) => setTitle(e.target.value)}
            />
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => setRenaming(null)}
              >
                Huỷ
              </Button>
              <LoadingButton
                type="submit"
                loading={rename.isPending}
                disabled={!title.trim()}
              >
                Lưu
              </LoadingButton>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <AlertDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Xoá cuộc trò chuyện?</AlertDialogTitle>
            <AlertDialogDescription className="truncate">
              {deleting?.title}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Huỷ</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              disabled={remove.isPending}
              onClick={(e) => {
                e.preventDefault()
                if (deleting) remove.mutate(deleting.id)
              }}
            >
              Xoá
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </nav>
  )
}
