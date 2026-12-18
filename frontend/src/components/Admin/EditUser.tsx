import { zodResolver } from "@hookform/resolvers/zod"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Pencil } from "lucide-react"
import { useMemo, useState } from "react"
import { useForm } from "react-hook-form"
import { z } from "zod"

import { type UserPublic, UsersService, type UserUpdate } from "@/client"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { DropdownMenuItem } from "@/components/ui/dropdown-menu"
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form"
import { Input } from "@/components/ui/input"
import { LoadingButton } from "@/components/ui/loading-button"
import useCustomToast from "@/hooks/useCustomToast"
import { loginEmailSchema } from "@/lib/emailValidation"
import { type Locale, t as tLocale, tx as txLocale, useI18n } from "@/lib/i18n"
import {
  fullNameSchema,
  MAX_PASSWORD_LENGTH,
  optionalNewPasswordSchema,
} from "@/lib/passwordValidation"
import { handleError } from "@/utils"
import { AccessField, accessOf, fromAccess } from "./access"

function buildFormSchema(locale: Locale) {
  return z
    .object({
      // syntax only here: the API checks a new address against the domain rules
      email: loginEmailSchema(),
      full_name: fullNameSchema({ required: false }),
      password: optionalNewPasswordSchema(),
      confirm_password: z
        .string()
        .max(MAX_PASSWORD_LENGTH, {
          message: tLocale(
            "validation.password.too_long",
            { max: MAX_PASSWORD_LENGTH },
            locale,
          ),
        })
        .optional(),
      access: z.enum(["applicant", "reviewer"]),
      is_active: z.boolean().optional(),
    })
    .refine(
      (data) => !data.password || data.password === data.confirm_password,
      {
        message: txLocale(
          "Passwords do not match",
          "Hai mật khẩu chưa khớp",
          locale,
        ),
        path: ["confirm_password"],
      },
    )
}

type FormData = z.infer<ReturnType<typeof buildFormSchema>>

interface EditUserProps {
  user: UserPublic
  onSuccess: () => void
}

const EditUser = ({ user, onSuccess }: EditUserProps) => {
  const { locale, t, tx } = useI18n()
  const [isOpen, setIsOpen] = useState(false)
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const formSchema = useMemo(() => buildFormSchema(locale), [locale])

  const form = useForm<FormData>({
    resolver: zodResolver(formSchema),
    mode: "onSubmit",
    reValidateMode: "onChange",
    defaultValues: {
      email: user.email,
      full_name: user.full_name ?? undefined,
      access: accessOf(user),
      is_active: user.is_active,
    },
  })

  const mutation = useMutation({
    mutationFn: (data: UserUpdate) =>
      UsersService.updateUser({ path: { user_id: user.id }, body: data }),
    onSuccess: () => {
      showSuccessToast(
        tx("User updated successfully", "Đã cập nhật người dùng thành công"),
      )
      setIsOpen(false)
      onSuccess()
    },
    onError: handleError.bind(showErrorToast),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["users"] })
      queryClient.invalidateQueries({ queryKey: ["view", "admin-users"] })
    },
  })

  const onSubmit = (data: FormData) => {
    if (mutation.isPending) return
    // exclude confirm_password from submission data and remove password if empty
    const { confirm_password: _, access, ...rest } = data
    const submitData: UserUpdate = { ...rest, ...fromAccess(access) }
    if (!submitData.password) {
      delete submitData.password
    }
    // an unchanged address is not re-validated against the new-address rules
    if (submitData.email === user.email.trim().toLowerCase()) {
      delete submitData.email
    }
    mutation.mutate(submitData)
  }

  return (
    <Dialog open={isOpen} onOpenChange={setIsOpen}>
      <DropdownMenuItem
        onSelect={(e) => e.preventDefault()}
        onClick={() => setIsOpen(true)}
      >
        <Pencil />
        {tx("Edit user", "Sửa người dùng")}
      </DropdownMenuItem>
      <DialogContent className="sm:max-w-md">
        <Form {...form}>
          <form onSubmit={form.handleSubmit(onSubmit)}>
            <DialogHeader>
              <DialogTitle>{tx("Edit user", "Sửa người dùng")}</DialogTitle>
              <DialogDescription>
                {tx(
                  "Update the user details below.",
                  "Cập nhật thông tin người dùng bên dưới.",
                )}
              </DialogDescription>
            </DialogHeader>
            <div className="grid gap-4 py-4">
              <FormField
                control={form.control}
                name="email"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>
                      Email <span className="text-destructive">*</span>
                    </FormLabel>
                    <FormControl>
                      <Input
                        placeholder="Email"
                        type="email"
                        {...field}
                        required
                      />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />

              <FormField
                control={form.control}
                name="full_name"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>{tx("Full name", "Họ và tên")}</FormLabel>
                    <FormControl>
                      <Input
                        placeholder={tx("Full name", "Họ và tên")}
                        type="text"
                        {...field}
                      />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />

              <FormField
                control={form.control}
                name="password"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>{tx("Set password", "Đặt mật khẩu")}</FormLabel>
                    <FormControl>
                      <Input
                        placeholder={tx("Password", "Mật khẩu")}
                        type="password"
                        {...field}
                      />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />

              <FormField
                control={form.control}
                name="confirm_password"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>
                      {tx("Confirm password", "Xác nhận mật khẩu")}
                    </FormLabel>
                    <FormControl>
                      <Input
                        placeholder={tx("Password", "Mật khẩu")}
                        type="password"
                        {...field}
                      />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />

              <AccessField control={form.control} name="access" />

              <FormField
                control={form.control}
                name="is_active"
                render={({ field }) => (
                  <FormItem className="flex items-center gap-3 space-y-0">
                    <FormControl>
                      <Checkbox
                        checked={field.value}
                        onCheckedChange={field.onChange}
                      />
                    </FormControl>
                    <FormLabel className="font-normal">
                      {tx("Active account", "Đang hoạt động")}
                    </FormLabel>
                  </FormItem>
                )}
              />
            </div>

            <DialogFooter>
              <DialogClose asChild>
                <Button variant="outline" disabled={mutation.isPending}>
                  {t("common.cancel")}
                </Button>
              </DialogClose>
              <LoadingButton type="submit" loading={mutation.isPending}>
                {t("common.save")}
              </LoadingButton>
            </DialogFooter>
          </form>
        </Form>
      </DialogContent>
    </Dialog>
  )
}

export default EditUser
