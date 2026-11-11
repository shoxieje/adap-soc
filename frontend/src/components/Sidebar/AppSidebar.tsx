import { IdCard, LayoutDashboard, Users } from "lucide-react"

import { SidebarAppearance } from "@/components/Common/Appearance"
import { Logo } from "@/components/Common/Logo"
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarHeader,
} from "@/components/ui/sidebar"
import useAuth from "@/hooks/useAuth"
import { type Role, useRole } from "@/lib/role"
import { DevRoleSwitcher } from "./DevRoleSwitcher"
import { type Item, Main } from "./Main"
import { User } from "./User"

const onboarding: Item = {
  icon: IdCard,
  title: "Onboarding",
  path: "/onboarding",
}
const dashboard: Item = {
  icon: LayoutDashboard,
  title: "Dashboard",
  path: "/dashboard",
}
const admin: Item = { icon: Users, title: "Admin", path: "/admin" }

const itemsByRole: Record<Role, Item[]> = {
  applicant: [onboarding],
  reviewer: [dashboard],
  admin: [dashboard, admin],
}

export function AppSidebar() {
  const { user: currentUser } = useAuth()
  const role = useRole()

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader className="px-4 py-6 group-data-[collapsible=icon]:px-0 group-data-[collapsible=icon]:items-center">
        <Logo variant="responsive" />
      </SidebarHeader>
      <SidebarContent>
        <Main items={role ? itemsByRole[role] : []} />
      </SidebarContent>
      <SidebarFooter>
        <DevRoleSwitcher />
        <SidebarAppearance />
        <User user={currentUser} />
      </SidebarFooter>
    </Sidebar>
  )
}

export default AppSidebar
