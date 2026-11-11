import { useNavigate } from "@tanstack/react-router"

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { HOME, ROLES, type Role, setDevRole, useRole } from "@/lib/role"

/** Dev only (`bun run dev`): view the app as another role until the backend has roles. */
export function DevRoleSwitcher() {
  const role = useRole()
  const navigate = useNavigate()

  if (!import.meta.env.DEV || !role) return null

  const onChange = (value: string) => {
    const next = value as Role
    setDevRole(next)
    navigate({ to: HOME[next] })
  }

  return (
    <div className="px-2 group-data-[collapsible=icon]:hidden">
      <p className="mb-1 text-xs text-muted-foreground">Dev: view as</p>
      <Select value={role} onValueChange={onChange}>
        <SelectTrigger size="sm" className="w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {ROLES.map((r) => (
            <SelectItem key={r} value={r}>
              {r}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  )
}
