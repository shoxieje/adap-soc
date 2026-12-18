import { zodResolver } from "@hookform/resolvers/zod"
import { useMutation } from "@tanstack/react-query"
import { useMemo } from "react"
import { useForm } from "react-hook-form"
import { z } from "zod"

import { type UpdatePassword, UsersService } from "@/client"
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
import useCustomToast from "@/hooks/useCustomToast"
import { type Locale, t, tx, useI18n } from "@/lib/i18n"
import {
  existingPasswordSchema,
  MAX_PASSWORD_LENGTH,
  newPasswordSchema,
} from "@/lib/passwordValidation"
import { handleError } from "@/utils"

function buildFormSchema(locale: Locale) {
  return z
    .object({
      current_password: existingPasswordSchema(),
      new_password: newPasswordSchema(),
      confirm_password: z
        .string()
        .min(1, {
          message: tx(
            "Confirm your new password",
            "Nhập lại mật khẩu mới",
            locale,
          ),
        })
        .max(MAX_PASSWORD_LENGTH, {
          message: t(
            "validation.password.too_long",
            { max: MAX_PASSWORD_LENGTH },
            locale,
          ),
        }),
    })
    .refine((data) => data.new_password !== data.current_password, {
      message: tx(
        "New password must be different from your current password",
        "Mật khẩu mới phải khác mật khẩu hiện tại",
        locale,
      ),
      path: ["new_password"],
    })
    .refine((data) => data.new_password === data.confirm_password, {
      message: tx("Passwords do not match", "Hai mật khẩu chưa khớp", locale),
      path: ["confirm_password"],
    })
}

type FormData = z.infer<ReturnType<typeof buildFormSchema>>

const ChangePassword = () => {
  const { locale, tx: txUi } = useI18n()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const formSchema = useMemo(() => buildFormSchema(locale), [locale])
  const form = useForm<FormData>({
    resolver: zodResolver(formSchema),
    mode: "onSubmit",
    reValidateMode: "onChange",
    defaultValues: {
      current_password: "",
      new_password: "",
      confirm_password: "",
    },
  })

  const mutation = useMutation({
    mutationFn: (data: UpdatePassword) =>
      UsersService.updatePasswordMe({ body: data }),
    onSuccess: () => {
      showSuccessToast(txUi("Password updated", "Đã đổi mật khẩu"))
      form.reset()
    },
    onError: handleError.bind(showErrorToast),
  })

  const onSubmit = async (data: FormData) => {
    if (mutation.isPending) return
    const { confirm_password: _, ...payload } = data
    mutation.mutate(payload)
  }

  return (
    <div className="flex flex-col gap-5">
      <h2 className="text-base font-medium">
        {txUi("Change password", "Đổi mật khẩu")}
      </h2>
      <Form {...form}>
        <form
          onSubmit={form.handleSubmit(onSubmit)}
          className="flex flex-col gap-4"
        >
          <FormField
            control={form.control}
            name="current_password"
            render={({ field, fieldState }) => (
              <FormItem>
                <FormLabel>
                  {txUi("Current password", "Mật khẩu hiện tại")}
                </FormLabel>
                <FormControl>
                  <PasswordInput
                    data-testid="current-password-input"
                    placeholder="••••••••"
                    aria-invalid={fieldState.invalid}
                    {...field}
                  />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />

          <FormField
            control={form.control}
            name="new_password"
            render={({ field, fieldState }) => (
              <FormItem>
                <FormLabel>{txUi("New password", "Mật khẩu mới")}</FormLabel>
                <FormControl>
                  <PasswordInput
                    data-testid="new-password-input"
                    placeholder="••••••••"
                    aria-invalid={fieldState.invalid}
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
            render={({ field, fieldState }) => (
              <FormItem>
                <FormLabel>
                  {txUi("Confirm new password", "Nhập lại mật khẩu mới")}
                </FormLabel>
                <FormControl>
                  <PasswordInput
                    data-testid="confirm-password-input"
                    placeholder="••••••••"
                    aria-invalid={fieldState.invalid}
                    {...field}
                  />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />

          <LoadingButton
            type="submit"
            loading={mutation.isPending}
            className="self-start"
          >
            {txUi("Change password", "Đổi mật khẩu")}
          </LoadingButton>
        </form>
      </Form>
    </div>
  )
}

export default ChangePassword
