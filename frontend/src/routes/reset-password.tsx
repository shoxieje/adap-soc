import { zodResolver } from "@hookform/resolvers/zod"
import { useMutation } from "@tanstack/react-query"
import {
  createFileRoute,
  Link as RouterLink,
  redirect,
  useNavigate,
} from "@tanstack/react-router"
import { useMemo } from "react"
import { useForm } from "react-hook-form"
import { z } from "zod"

import { LoginService } from "@/client"
import { AuthLayout } from "@/components/Common/AuthLayout"
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form"
import { LoadingButton } from "@/components/ui/loading-button"
import { PasswordInput } from "@/components/ui/password-input"
import { isLoggedIn } from "@/hooks/useAuth"
import useCustomToast from "@/hooks/useCustomToast"
import { type Locale, t as tLocale, tx as txLocale, useI18n } from "@/lib/i18n"
import {
  MAX_PASSWORD_LENGTH,
  newPasswordSchema,
} from "@/lib/passwordValidation"
import { HOME } from "@/lib/role"
import { handleError } from "@/utils"

const searchSchema = z.object({
  token: z.string().catch(""),
})

function buildFormSchema(locale: Locale) {
  return z
    .object({
      new_password: newPasswordSchema(),
      confirm_password: z
        .string()
        .min(1, {
          message: txLocale(
            "Password confirmation is required",
            "Vui lòng nhập lại mật khẩu",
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
    })
    .refine((data) => data.new_password === data.confirm_password, {
      message: txLocale(
        "Passwords do not match",
        "Hai mật khẩu chưa khớp",
        locale,
      ),
      path: ["confirm_password"],
    })
}

type FormData = z.infer<ReturnType<typeof buildFormSchema>>

export const Route = createFileRoute("/reset-password")({
  component: ResetPassword,
  validateSearch: searchSchema,
  beforeLoad: async ({ search }) => {
    if (isLoggedIn()) {
      throw redirect({ to: HOME })
    }
    if (!search.token) {
      throw redirect({ to: "/login" })
    }
  },
  head: () => ({
    meta: [
      {
        title: txLocale(
          "Reset password · Adap SOC",
          "Đặt lại mật khẩu · Adap SOC",
        ),
      },
    ],
  }),
})

function ResetPassword() {
  const { locale, tx } = useI18n()
  const { token } = Route.useSearch()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const navigate = useNavigate()
  const formSchema = useMemo(() => buildFormSchema(locale), [locale])

  const form = useForm<FormData>({
    resolver: zodResolver(formSchema),
    mode: "onSubmit",
    reValidateMode: "onChange",
    defaultValues: {
      new_password: "",
      confirm_password: "",
    },
  })

  const mutation = useMutation({
    mutationFn: (data: { new_password: string; token: string }) =>
      LoginService.resetPassword({ body: data }),
    onSuccess: () => {
      showSuccessToast(
        tx("Password updated successfully", "Đã đặt lại mật khẩu thành công"),
      )
      form.reset()
      navigate({ to: "/login" })
    },
    onError: handleError.bind(showErrorToast),
  })

  const onSubmit = (data: FormData) => {
    if (mutation.isPending) return
    mutation.mutate({ new_password: data.new_password, token })
  }

  return (
    <AuthLayout>
      <Form {...form}>
        <form
          onSubmit={form.handleSubmit(onSubmit)}
          className="flex flex-col gap-6"
        >
          <div className="flex flex-col gap-1.5">
            <h1 className="text-3xl font-semibold tracking-[-0.03em]">
              {tx("Set a new password", "Đặt mật khẩu mới")}
            </h1>
            <p className="text-sm text-muted-foreground">
              {tx("At least 8 characters.", "Ít nhất 8 ký tự.")}
            </p>
          </div>

          <div className="grid gap-4">
            <FormField
              control={form.control}
              name="new_password"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>{tx("New password", "Mật khẩu mới")}</FormLabel>
                  <FormControl>
                    <PasswordInput
                      data-testid="new-password-input"
                      placeholder={tx("New password", "Mật khẩu mới")}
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
                    <PasswordInput
                      data-testid="confirm-password-input"
                      placeholder={tx("Confirm password", "Xác nhận mật khẩu")}
                      {...field}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <LoadingButton
              type="submit"
              className="w-full"
              loading={mutation.isPending}
            >
              {tx("Reset password", "Đặt lại mật khẩu")}
            </LoadingButton>
          </div>

          <div className="text-sm text-muted-foreground">
            {tx("Remember your password?", "Nhớ mật khẩu rồi?")}{" "}
            <RouterLink
              to="/login"
              className="font-medium text-foreground underline underline-offset-4"
            >
              {tx("Sign in", "Đăng nhập")}
            </RouterLink>
          </div>
        </form>
      </Form>
    </AuthLayout>
  )
}
