import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { useState } from "react"

import { getLog } from "@/api/ekyc"
import type { LogEntry } from "@/api/types"
import { ACTOR } from "@/components/Staff/labels"
import { Input } from "@/components/ui/input"
import { dateTime } from "@/lib/format"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/log")({
  component: Log,
  beforeLoad: requireApp("staff"),
  head: () => ({ meta: [{ title: "Nhật ký · Agentic KYC/AML" }] }),
})

function Ref({ r }: { r: NonNullable<LogEntry["ref"]> }) {
  const cls = "tabular-nums text-xs text-muted-foreground hover:text-foreground"
  if (r.kind === "kyc")
    return (
      <Link to="/dashboard/$caseId" params={{ caseId: r.id }} className={cls}>
        {r.id}
      </Link>
    )
  if (r.kind === "aml")
    return (
      <Link
        to="/dashboard/alerts/$alertId"
        params={{ alertId: r.id }}
        className={cls}
      >
        {r.id}
      </Link>
    )
  return (
    <Link to="/accounts" search={{ open: r.id }} className={cls}>
      tài khoản
    </Link>
  )
}

function Log() {
  const [actor, setActor] = useState<LogEntry["actor"] | "">("")
  const [q, setQ] = useState("")
  const log = useQuery({
    queryKey: ["log", actor, q],
    queryFn: () => getLog({ actor: actor || undefined, q: q || undefined }),
    placeholderData: keepPreviousData,
  })

  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-2xl font-semibold tracking-tight">
          Nhật ký
        </h1>
        <Input
          placeholder="Tìm trong nhật ký"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          className="w-64"
        />
      </div>
      <div className="flex flex-wrap gap-1 border-b pb-2 text-sm">
        {(
          [["", "Tất cả"], ...Object.entries(ACTOR)] as [
            LogEntry["actor"] | "",
            string,
          ][]
        ).map(([k, label]) => (
          <button
            key={k}
            type="button"
            onClick={() => setActor(k)}
            className={cn(
              "rounded-md px-2.5 py-1",
              actor === k
                ? "bg-accent font-medium"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {label}
          </button>
        ))}
      </div>
      <ol className="flex flex-col divide-y">
        {log.data?.map((l) => (
          <li
            key={l.id}
            className="grid grid-cols-[110px_100px_1fr] items-baseline gap-3 py-2.5 text-sm"
          >
            <span className="tabular-nums text-xs text-muted-foreground">
              {dateTime(l.at)}
            </span>
            <span
              className={cn(
                "text-xs",
                l.actor === "reviewer"
                  ? "font-medium"
                  : "text-muted-foreground",
              )}
            >
              {ACTOR[l.actor]}
            </span>
            <span className="flex flex-wrap items-baseline gap-x-2">
              <span>{l.text}</span>
              {l.ref && <Ref r={l.ref} />}
            </span>
          </li>
        ))}
        {log.data?.length === 0 && (
          <li className="py-10 text-center text-sm text-muted-foreground">
            Không có dòng nào.
          </li>
        )}
      </ol>
    </div>
  )
}
