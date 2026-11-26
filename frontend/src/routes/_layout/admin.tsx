import { createFileRoute } from "@tanstack/react-router"
import { useMemo } from "react"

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
import { requireApp } from "@/lib/role"
import { cn } from "@/lib/utils"

export const Route = createFileRoute("/_layout/admin")({
  component: Admin,
  beforeLoad: requireApp("staff", { admin: true }),
  head: () => ({
    meta: [{ title: "Nhân viên · Agentic KYC/AML" }],
  }),
})

const ROLE_LABEL: Record<Access, string> = {
  applicant: "Khách hàng",
  reviewer: "Người duyệt",
  admin: "Quản trị",
}

const userSource = localSource<UserPublic>(
  async () =>
    (await UsersService.readUsers({ query: { skip: 0, limit: 100 } })).data
      .data,
  {
    text: (u) => `${u.full_name ?? ""} ${u.email} ${ROLE_LABEL[accessOf(u)]}`,
    facets: [
      {
        id: "role",
        label: "Vai trò",
        value: (u) => accessOf(u),
        labelOf: (v) => ROLE_LABEL[v as Access] ?? v,
      },
      {
        id: "status",
        label: "Trạng thái",
        value: (u) => (u.is_active ? "active" : "inactive"),
        labelOf: (v) => (v === "active" ? "Đang hoạt động" : "Ngừng hoạt động"),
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
  const { user: currentUser } = useAuth()
  const columns = useMemo<Column<UserPublic>[]>(
    () => [
      {
        id: "full_name",
        label: "Họ tên",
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
                Bạn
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
        label: "Vai trò",
        sortable: true,
        cell: (u) => ROLE_LABEL[accessOf(u)],
      },
      {
        id: "status",
        label: "Trạng thái",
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
              {u.is_active ? "Đang hoạt động" : "Ngừng hoạt động"}
            </span>
          </div>
        ),
      },
      {
        id: "actions",
        label: "Thao tác",
        align: "right",
        cell: (u) => (
          <div className="flex justify-end">
            <UserActionsMenu user={u} />
          </div>
        ),
      },
    ],
    [currentUser?.id],
  )

  return (
    <StaffTable
      id="admin-users"
      title="Nhân viên"
      columns={columns}
      source={userSource}
      rowId={(u) => u.id}
      initialSort={{ id: "full_name", desc: false }}
      searchHint="Tìm theo họ tên hoặc email"
      toolbar={<AddUser />}
    />
  )
}
