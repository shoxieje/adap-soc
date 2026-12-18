import { useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useEffect, useMemo, useRef } from "react"

import { type UserPublic, UsersService } from "@/client"
import AddUser from "@/components/Admin/AddUser"
import { type Access, accessOf } from "@/components/Admin/access"
import { UserActionsMenu } from "@/components/Admin/UserActionsMenu"
import {
  type Column,
  localSource,
  StaffTable,
} from "@/components/Data/StaffTable"
import { Badge } from "@/components/ui/badge"
import useAuth from "@/hooks/useAuth"
import { localizedRecord, tx as txLocale, useI18n } from "@/lib/i18n"
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/admin")({
  component: Admin,
  beforeLoad: requireApp("staff"),
  head: () => ({
    meta: [{ title: txLocale("Staff · Adap SOC", "Nhân viên · Adap SOC") }],
  }),
})

const ROLE_LABEL: Record<Access, string> = localizedRecord<Access>({
  applicant: ["Customer", "Khách hàng"],
  reviewer: ["Staff", "Nhân viên"],
})

const userSource = localSource<UserPublic>(
  async () =>
    (await UsersService.readUsers({ query: { skip: 0, limit: 100 } })).data
      .data,
  {
    text: (u) => `${u.full_name ?? ""} ${u.email} ${ROLE_LABEL[accessOf(u)]}`,
    facets: [
      {
        id: "role",
        get label() {
          return txLocale("Role", "Vai trò")
        },
        value: (u) => accessOf(u),
        labelOf: (v) => ROLE_LABEL[v as Access] ?? v,
      },
      {
        id: "status",
        get label() {
          return txLocale("Status", "Trạng thái")
        },
        value: (u) => (u.is_active ? "active" : "inactive"),
        labelOf: (v) =>
          v === "active"
            ? txLocale("Active", "Đang hoạt động")
            : txLocale("Inactive", "Ngừng hoạt động"),
      },
    ],
    sort: {
      full_name: (u) => (u.full_name ?? u.email).toLowerCase(),
      email: (u) => u.email.toLowerCase(),
      role: (u) => ROLE_LABEL[accessOf(u)],
    },
  },
)

function Admin() {
  const { locale, tx } = useI18n()
  const { user: currentUser } = useAuth()
  const qc = useQueryClient()
  const prevLocale = useRef(locale)

  useEffect(() => {
    if (prevLocale.current === locale) return
    prevLocale.current = locale
    void qc.invalidateQueries({ queryKey: ["view", "admin-users"] })
  }, [locale, qc])

  const columns = useMemo<Column<UserPublic>[]>(
    () => [
      {
        id: "full_name",
        label: txLocale("Full name", "Họ tên", locale),
        sortable: true,
        cell: (u) => (
          <div className="flex items-center gap-2">
            <span
              className={cn(
                "font-medium",
                !u.full_name && "text-muted-foreground",
              )}
            >
              {u.full_name || "—"}
            </span>
            {u.id === currentUser?.id && (
              <Badge variant="outline" className="text-xs">
                {txLocale("You", "Bạn", locale)}
              </Badge>
            )}
          </div>
        ),
      },
      {
        id: "email",
        label: "Email",
        sortable: true,
        className: "text-muted-foreground",
        cell: (u) => u.email,
      },
      {
        id: "role",
        label: txLocale("Role", "Vai trò", locale),
        sortable: true,
        cell: (u) => ROLE_LABEL[accessOf(u)],
      },
      {
        id: "status",
        label: txLocale("Status", "Trạng thái", locale),
        cell: (u) => (
          <div className="flex items-center gap-2">
            <span
              className={cn(
                "size-2 rounded-full",
                u.is_active
                  ? "bg-foreground"
                  : "border border-muted-foreground",
              )}
            />
            <span className={u.is_active ? "" : "text-muted-foreground"}>
              {u.is_active
                ? txLocale("Active", "Đang hoạt động", locale)
                : txLocale("Inactive", "Ngừng hoạt động", locale)}
            </span>
          </div>
        ),
      },
      {
        id: "actions",
        label: txLocale("Actions", "Thao tác", locale),
        align: "right",
        cell: (u) => (
          <div className="flex justify-end">
            <UserActionsMenu user={u} />
          </div>
        ),
      },
    ],
    [currentUser?.id, locale],
  )

  return (
    <StaffTable
      id="admin-users"
      title={tx("Staff", "Nhân viên")}
      columns={columns}
      source={userSource}
      rowId={(u) => u.id}
      initialSort={{ id: "full_name", desc: false }}
      searchHint={tx("Search by name or email", "Tìm theo họ tên hoặc email")}
      toolbar={<AddUser />}
    />
  )
}
