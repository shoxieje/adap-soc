import { zodResolver } from "@hookform/resolvers/zod"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Plus } from "lucide-react"
import { useMemo, useState } from "react"
import { useForm } from "react-hook-form"
import { z } from "zod"

import { type UserCreate, UsersService } from "@/client"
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
  DialogTrigger,
} from "@/components/ui/dialog"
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
import { emailSchema } from "@/lib/emailValidation"
import { type Locale, t as tLocale, tx as txLocale, useI18n } from "@/lib/i18n"
import {
  fullNameSchema,
  MAX_PASSWORD_LENGTH,
  newPasswordSchema,
} from "@/lib/passwordValidation"
import { handleError } from "@/utils"
import { AccessField, fromAccess } from "./access"

function buildFormSchema(locale: Locale) {
  return z
    .object({
      email: emailSchema(),
      full_name: fullNameSchema({ required: false }),
      password: newPasswordSchema(),
      confirm_password: z
        .string()
        .min(1, {
          message: txLocale(
            "Please confirm your password",
            "Nhập lại mật khẩu",
            locale,
          ),
        })
        .max(MAX_PASSWORD_LENGTH, {
          message: tLocale(
            "validation.password.too_long",
            { max: MAX_PASSWORD_LENGTH },
            locale,
          ),
        }),
      access: z.enum(["applicant", "reviewer"]),
      is_active: z.boolean(),
    })
    .refine((data) => data.password === data.confirm_password, {
      message: txLocale(
        "Passwords do not match",
        "Hai mật khẩu chưa khớp",
        locale,
      ),
      path: ["confirm_password"],
    })
}

type FormData = z.infer<ReturnType<typeof buildFormSchema>>

const AddUser = () => {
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
      email: "",
      full_name: "",
      password: "",
      confirm_password: "",
      access: "applicant",
      is_active: true,
    },
  })

  const mutation = useMutation({
    mutationFn: (data: UserCreate) => UsersService.createUser({ body: data }),
    onSuccess: () => {
      showSuccessToast(
        tx("User created successfully", "Đã tạo người dùng thành công"),
      )
      form.reset()
      setIsOpen(false)
    },
    onError: handleError.bind(showErrorToast),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["users"] })
      queryClient.invalidateQueries({ queryKey: ["view", "admin-users"] })
    },
  })

  const onSubmit = ({ access, confirm_password: _, ...data }: FormData) => {
    if (mutation.isPending) return
    mutation.mutate({ ...data, ...fromAccess(access) })
  }

  return (
    <Dialog open={isOpen} onOpenChange={setIsOpen}>
      <DialogTrigger asChild>
        <Button size="sm">
          <Plus className="size-4" />
          {tx("Add staff", "Thêm nhân viên")}
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{tx("Add user", "Thêm người dùng")}</DialogTitle>
          <DialogDescription>
            {tx(
              "Fill in the form below to add a new user to the system.",
              "Điền thông tin bên dưới để thêm người dùng mới vào hệ thống.",
            )}
          </DialogDescription>
        </DialogHeader>
        <Form {...form}>
          <form onSubmit={form.handleSubmit(onSubmit)}>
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
                    <FormLabel>
                      {tx("Set password", "Đặt mật khẩu")}{" "}
                      <span className="text-destructive">*</span>
                    </FormLabel>
                    <FormControl>
                      <Input
                        placeholder={tx("Password", "Mật khẩu")}
                        type="password"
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
                name="confirm_password"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>
                      {tx("Confirm password", "Xác nhận mật khẩu")}{" "}
                      <span className="text-destructive">*</span>
                    </FormLabel>
                    <FormControl>
                      <Input
                        placeholder={tx("Password", "Mật khẩu")}
                        type="password"
                        {...field}
                        required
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

export default AddUser
