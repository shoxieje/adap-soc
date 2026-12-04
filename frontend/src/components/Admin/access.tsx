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

/** What staff pick for an account: its role (D-037). Every reviewer is full staff. */
export type Access = "applicant" | "reviewer"

export const ACCESS: { value: Access; label: string; hint: string }[] = [
  { value: "applicant", label: "Applicant", hint: "Verifies their identity" },
  { value: "reviewer", label: "Reviewer", hint: "Staff: cases, alerts, users" },
]

export const accessOf = (u: UserPublic): Access =>
  u.role === "reviewer" ? "reviewer" : "applicant"

export const fromAccess = (a: Access) => ({ role: a })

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
