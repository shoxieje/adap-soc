import { zodResolver } from "@hookform/resolvers/zod"
import {
  createFileRoute,
  Link as RouterLink,
  redirect,
} from "@tanstack/react-router"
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
import { APP, MOCK } from "@/lib/role"
import { extractErrorMessage } from "@/utils"

const formSchema = z.object({
  username: z.email({ message: "Email chưa đúng" }),
  password: z
    .string()
    .min(1, { message: "Nhập mật khẩu" })
    .min(8, { message: "Mật khẩu có ít nhất 8 ký tự" }),
}) satisfies z.ZodType<AccessToken>

type FormData = z.infer<typeof formSchema>

export const Route = createFileRoute("/login")({
  component: Login,
  beforeLoad: async () => {
    if (isLoggedIn()) {
      throw redirect({
        to: "/",
      })
    }
  },
  head: () => ({
    meta: [
      {
        title: "Đăng nhập · Agentic KYC/AML",
      },
    ],
  }),
})

function Login() {
  const { loginMutation } = useAuth()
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
          <div className="flex flex-col gap-1.5 text-center">
            <h1 className="text-xl font-semibold tracking-tight">
              {APP === "staff" ? "Đăng nhập nhân viên" : "Đăng nhập"}
            </h1>
            <p className="text-[13px] text-muted-foreground">
              {APP === "staff"
                ? "Dành cho thẩm định viên. Tài khoản do quản trị viên tạo."
                : "Dùng email và mật khẩu bạn đã đăng ký."}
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
                      placeholder="ban@example.com"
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
                    <FormLabel>Mật khẩu</FormLabel>
                    <RouterLink
                      to="/recover-password"
                      className="ml-auto text-xs text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
                    >
                      Quên mật khẩu?
                    </RouterLink>
                  </div>
                  <FormControl>
                    <PasswordInput
                      data-testid="password-input"
                      placeholder="Mật khẩu"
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
              Đăng nhập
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
              Dữ liệu mẫu: đăng nhập bằng{" "}
              <span className="tabular-nums">
                {APP === "staff" ? "reviewer@example.com" : "khach@example.com"}
              </span>{" "}
              với mật khẩu bất kỳ từ 8 ký tự.
            </p>
          )}

          {APP === "applicant" && (
            <div className="text-center text-[13px] text-muted-foreground">
              Chưa có tài khoản?{" "}
              <RouterLink
                to="/signup"
                className="font-medium text-foreground underline underline-offset-4"
              >
                Đăng ký
              </RouterLink>
            </div>
          )}
        </form>
      </Form>
    </AuthLayout>
  )
}
