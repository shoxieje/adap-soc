import type { Control, FieldValues, Path } from "react-hook-form"

import type { UserPublic } from "@/client"
import {
  FormControl,
  FormField,
  FormItem,
  FormLabel,
} from "@/components/ui/form"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

/** What an admin picks for an account: an admin is a reviewer with `is_superuser` (D-037). */
export type Access = "applicant" | "reviewer" | "admin"

export const ACCESS: { value: Access; label: string; hint: string }[] = [
  { value: "applicant", label: "Applicant", hint: "Verifies their identity" },
  { value: "reviewer", label: "Reviewer", hint: "Decides cases and alerts" },
  { value: "admin", label: "Admin", hint: "Reviewer who also manages users" },
]

export const accessOf = (u: UserPublic): Access =>
  u.is_superuser ? "admin" : u.role === "reviewer" ? "reviewer" : "applicant"

export const fromAccess = (a: Access) => ({
  role: a === "applicant" ? ("applicant" as const) : ("reviewer" as const),
  is_superuser: a === "admin",
})

export function AccessField<T extends FieldValues>({
  control,
  name,
}: {
  control: Control<T>
  name: Path<T>
}) {
  return (
    <FormField
      control={control}
      name={name}
      render={({ field }) => (
        <FormItem>
          <FormLabel>Role</FormLabel>
          <Select value={field.value} onValueChange={field.onChange}>
            <FormControl>
              <SelectTrigger className="w-full">
                <SelectValue />
              </SelectTrigger>
            </FormControl>
            <SelectContent>
              {ACCESS.map((a) => (
                <SelectItem key={a.value} value={a.value}>
                  {a.label}
                  <span className="text-muted-foreground">· {a.hint}</span>
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </FormItem>
      )}
    />
  )
}
