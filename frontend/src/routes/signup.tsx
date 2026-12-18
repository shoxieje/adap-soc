import { zodResolver } from "@hookform/resolvers/zod"
import {
  createFileRoute,
  Link as RouterLink,
  redirect,
} from "@tanstack/react-router"
import { useMemo } from "react"
import { useForm } from "react-hook-form"
import { z } from "zod"
import { AuthLayout } from "@/components/Common/AuthLayout"
import { Checkbox } from "@/components/ui/checkbox"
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
import { emailSchema } from "@/lib/emailValidation"
import { type Locale, t as tLocale, tx as txLocale, useI18n } from "@/lib/i18n"
import {
  fullNameSchema,
  MAX_PASSWORD_LENGTH,
  newPasswordSchema,
} from "@/lib/passwordValidation"
import { APP, HOME } from "@/lib/role"

function buildFormSchema(locale: Locale) {
  return z
    .object({
      email: emailSchema(),
      full_name: fullNameSchema({ required: true }),
      password: newPasswordSchema(),
      confirm_password: z
        .string()
        .min(1, {
          message: txLocale(
            "Confirm your password",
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
      terms: z.literal(true, {
        message: txLocale(
          "You must agree to continue",
          "Cần đồng ý để tiếp tục",
          locale,
        ),
      }),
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

export const Route = createFileRoute("/signup")({
  component: SignUp,
  beforeLoad: async () => {
    // Staff accounts are created by staff, never by sign-up (D-037).
    if (APP === "staff") throw redirect({ to: "/login" })
    if (isLoggedIn()) {
      throw redirect({
        to: HOME,
      })
    }
  },
  head: () => ({
    meta: [
      {
        title: txLocale(
          "Open an account · Adap SOC",
          "Mở tài khoản · Adap SOC",
        ),
      },
    ],
  }),
})

function SignUp() {
  const { locale, t, tx } = useI18n()
  const { signUpMutation } = useAuth()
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
      terms: false as unknown as true,
    },
  })

  const onSubmit = (data: FormData) => {
    if (signUpMutation.isPending) return

    // exclude confirm_password from submission data
    const { confirm_password: _c, terms: _t, ...submitData } = data
    signUpMutation.mutate(submitData)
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
              {tx("Open an account", "Mở tài khoản")}
            </h1>
            <p className="text-sm text-muted-foreground">
              {tx(
                "Next, you will scan your ID card and complete a short face check—about two minutes.",
                "Sau đó bạn chụp căn cước và quay khuôn mặt, khoảng hai phút.",
              )}
            </p>
          </div>

          <div className="grid gap-4">
            <FormField
              control={form.control}
              name="full_name"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>{tx("Full name", "Họ và tên")}</FormLabel>
                  <FormControl>
                    <Input
                      data-testid="full-name-input"
                      placeholder={tx(
                        "As shown on your ID card",
                        "Như trên căn cước",
                      )}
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
              name="email"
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
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="password"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>{tx("Password", "Mật khẩu")}</FormLabel>
                  <FormControl>
                    <PasswordInput
                      data-testid="password-input"
                      placeholder={tx(
                        "At least 8 characters",
                        "Ít nhất 8 ký tự",
                      )}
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
                    {tx("Confirm password", "Nhập lại mật khẩu")}
                  </FormLabel>
                  <FormControl>
                    <PasswordInput
                      data-testid="confirm-password-input"
                      placeholder={tx("Confirm password", "Nhập lại mật khẩu")}
                      {...field}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="terms"
              render={({ field }) => (
                <FormItem>
                  <div className="flex items-start gap-2">
                    <FormControl>
                      <Checkbox
                        data-testid="terms-checkbox"
                        className="mt-0.5"
                        checked={field.value === true}
                        onCheckedChange={(v) => field.onChange(v === true)}
                      />
                    </FormControl>
                    <FormLabel className="block text-sm leading-5 font-normal text-muted-foreground">
                      {locale === "vi" ? (
                        <>
                          Tôi đồng ý với điều khoản sử dụng và cho phép dùng ảnh
                          căn cước, video khuôn mặt của tôi để xác minh danh
                          tính (
                          <a
                            href="/privacy"
                            target="_blank"
                            rel="noreferrer"
                            className="underline underline-offset-2"
                          >
                            quyền riêng tư
                          </a>
                          ).
                        </>
                      ) : (
                        <>
                          I agree to the terms of use and consent to using my ID
                          card photos and face video for identity verification (
                          <a
                            href="/privacy"
                            target="_blank"
                            rel="noreferrer"
                            className="underline underline-offset-2"
                          >
                            privacy policy
                          </a>
                          ).
                        </>
                      )}
                    </FormLabel>
                  </div>
                  <FormMessage />
                </FormItem>
              )}
            />

            <LoadingButton
              type="submit"
              className="w-full"
              loading={signUpMutation.isPending}
            >
              {t("common.continue")}
            </LoadingButton>
          </div>

          <div className="text-sm text-muted-foreground">
            {tx("Already have an account?", "Đã có tài khoản?")}{" "}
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
