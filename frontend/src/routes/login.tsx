import { zodResolver } from "@hookform/resolvers/zod"
import {
  createFileRoute,
  Link as RouterLink,
  redirect,
} from "@tanstack/react-router"
import { useMemo } from "react"
import { useForm } from "react-hook-form"
import { z } from "zod"

import type { Body_login_login_access_token as AccessToken } from "@/client"
import { AuthLayout } from "@/components/Common/AuthLayout"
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
import { PasswordInput } from "@/components/ui/password-input"
import useAuth, { isLoggedIn } from "@/hooks/useAuth"
import { loginEmailSchema } from "@/lib/emailValidation"
import { tx as txLocale, useI18n } from "@/lib/i18n"
import { existingPasswordSchema } from "@/lib/passwordValidation"
import { APP, type App, HOME, MOCK } from "@/lib/role"
import { cn } from "@/lib/utils"
import { extractErrorMessage } from "@/utils"

function buildFormSchema() {
  return z.object({
    username: loginEmailSchema(),
    password: existingPasswordSchema(),
  }) satisfies z.ZodType<AccessToken>
}

type FormData = z.infer<ReturnType<typeof buildFormSchema>>

export const Route = createFileRoute("/login")({
  component: Login,
  beforeLoad: async () => {
    if (isLoggedIn()) {
      throw redirect({
        to: HOME,
      })
    }
  },
  head: () => ({
    meta: [
      {
        title: txLocale("Sign in · Adap SOC", "Đăng nhập · Adap SOC"),
      },
    ],
  }),
})

function Login() {
  const { locale, tx } = useI18n()
  const { loginMutation } = useAuth()
  const formSchema = useMemo(() => {
    void locale
    return buildFormSchema()
  }, [locale])
  const form = useForm<FormData>({
    resolver: zodResolver(formSchema),
    mode: "onSubmit",
    reValidateMode: "onChange",
    defaultValues: {
      username: "",
      password: "",
    },
  })

  const onSubmit = (data: FormData) => {
    if (loginMutation.isPending) return
    loginMutation.mutate(data)
  }

  return (
    <AuthLayout>
      <Form {...form}>
        <form
          onSubmit={form.handleSubmit(onSubmit)}
          // A failed login stays on screen until the user edits a field.
          onChange={() => loginMutation.error && loginMutation.reset()}
          className="flex flex-col gap-6"
        >
          <AppSwitch />

          <div className="flex flex-col gap-1.5">
            <h1 className="text-3xl font-semibold tracking-[-0.03em]">
              {APP === "staff"
                ? tx("Staff sign in", "Đăng nhập nhân viên")
                : tx("Sign in", "Đăng nhập")}
            </h1>
            <p className="text-[13px] text-muted-foreground">
              {APP === "staff"
                ? tx(
                    "For reviewers and operations staff. Accounts are created by staff.",
                    "Dành cho thẩm định viên. Tài khoản do nhân viên tạo.",
                  )
                : tx(
                    "Use the email and password you registered with.",
                    "Dùng email và mật khẩu bạn đã đăng ký.",
                  )}
            </p>
          </div>

          <div className="grid gap-4">
            <FormField
              control={form.control}
              name="username"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Email</FormLabel>
                  <FormControl>
                    <Input
                      data-testid="email-input"
                      placeholder={tx("you@example.com", "ban@example.com")}
                      type="email"
                      {...field}
                    />
                  </FormControl>
                  <FormMessage className="text-xs" />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="password"
              render={({ field }) => (
                <FormItem>
                  <div className="flex items-center">
                    <FormLabel>{tx("Password", "Mật khẩu")}</FormLabel>
                    <RouterLink
                      to="/recover-password"
                      className="ml-auto text-xs text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
                    >
                      {tx("Forgot password?", "Quên mật khẩu?")}
                    </RouterLink>
                  </div>
                  <FormControl>
                    <PasswordInput
                      data-testid="password-input"
                      placeholder={tx("Password", "Mật khẩu")}
                      {...field}
                    />
                  </FormControl>
                  <FormMessage className="text-xs" />
                </FormItem>
              )}
            />

            <LoadingButton
              type="submit"
              className="mt-1 w-full"
              loading={loginMutation.isPending}
            >
              {tx("Sign in", "Đăng nhập")}
            </LoadingButton>

            {loginMutation.error && (
              <p
                role="alert"
                className="rounded-md bg-outcome-red-bg px-3 py-2 text-[13px] text-outcome-red-fg"
              >
                {extractErrorMessage(loginMutation.error)}
              </p>
            )}
          </div>

          {MOCK && (
            <p className="rounded-md bg-muted px-3 py-2 text-xs text-muted-foreground">
              {locale === "vi" ? (
                <>
                  Dữ liệu mẫu: đăng nhập bằng{" "}
                  <span className="tabular-nums">
                    {APP === "staff"
                      ? "reviewer@example.com"
                      : "khach@example.com"}
                  </span>{" "}
                  với mật khẩu bất kỳ từ 8 ký tự.
                </>
              ) : (
                <>
                  Sample data: sign in with{" "}
                  <span className="tabular-nums">
                    {APP === "staff"
                      ? "reviewer@example.com"
                      : "khach@example.com"}
                  </span>{" "}
                  and any password of at least 8 characters.
                </>
              )}
            </p>
          )}

          {APP === "applicant" && (
            <div className="text-center text-[13px] text-muted-foreground">
              {tx("Don't have an account?", "Chưa có tài khoản?")}{" "}
              <RouterLink
                to="/signup"
                className="font-medium text-foreground underline underline-offset-4"
              >
                {tx("Sign up", "Đăng ký")}
              </RouterLink>
            </div>
          )}
        </form>
      </Form>
    </AuthLayout>
  )
}

/** Which app this tab logs in to. A full page load: the app is fixed per load (lib/role). */
function AppSwitch() {
  const { tx } = useI18n()
  const apps: [App, string][] = [
    ["applicant", tx("Customer", "Khách hàng")],
    ["staff", tx("Staff", "Nhân viên")],
  ]
  return (
    <nav
      aria-label={tx("Sign in as", "Đăng nhập với tư cách")}
      className="grid grid-cols-2 rounded-md bg-muted p-1 text-[13px]"
    >
      {apps.map(([app, label]) => (
        <a
          key={app}
          href={`/login?app=${app}`}
          aria-current={app === APP ? "page" : undefined}
          className={cn(
            "rounded px-3 py-1.5 text-center font-medium",
            app === APP
              ? "bg-background text-foreground shadow-sm"
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          {label}
        </a>
      ))}
    </nav>
  )
}
