import { zodResolver } from "@hookform/resolvers/zod"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useMemo, useState } from "react"
import { useForm } from "react-hook-form"
import { z } from "zod"

import { UsersService, type UserUpdateMe } from "@/client"
import { Button } from "@/components/ui/button"
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { LoadingButton } from "@/components/ui/loading-button"
import useAuth from "@/hooks/useAuth"
import useCustomToast from "@/hooks/useCustomToast"
import { useI18n } from "@/lib/i18n"
import { fullNameSchema } from "@/lib/passwordValidation"
import { cn } from "@/lib/utils"
import { handleError } from "@/utils"

function buildFormSchema() {
  return z.object({
    full_name: fullNameSchema({ required: false }),
  })
}

type FormData = z.infer<ReturnType<typeof buildFormSchema>>

const UserInformation = () => {
  const { locale, t, tx } = useI18n()
  const queryClient = useQueryClient()
  const { showSuccessToast, showErrorToast } = useCustomToast()
  const [editMode, setEditMode] = useState(false)
  const { user: currentUser } = useAuth()
  const formSchema = useMemo(() => {
    void locale
    return buildFormSchema()
  }, [locale])

  const form = useForm<FormData>({
    resolver: zodResolver(formSchema),
    mode: "onSubmit",
    reValidateMode: "onChange",
    defaultValues: {
      full_name: currentUser?.full_name ?? undefined,
    },
  })

  const toggleEditMode = () => {
    setEditMode(!editMode)
  }

  const mutation = useMutation({
    mutationFn: (data: UserUpdateMe) =>
      UsersService.updateUserMe({ body: data }),
    onSuccess: () => {
      showSuccessToast(tx("Profile saved", "Đã lưu thông tin"))
      toggleEditMode()
    },
    onError: handleError.bind(showErrorToast),
    onSettled: () => {
      queryClient.invalidateQueries()
    },
  })

  const onSubmit = (data: FormData) => {
    if (mutation.isPending) return
    const updateData: UserUpdateMe = {}

    // only include fields that have changed
    if (data.full_name !== currentUser?.full_name) {
      updateData.full_name = data.full_name
    }

    if (Object.keys(updateData).length === 0) return
    mutation.mutate(updateData)
  }

  const onCancel = () => {
    form.reset()
    toggleEditMode()
  }

  return (
    <div className="flex flex-col gap-5">
      <h2 className="text-base font-medium">
        {tx("Personal details", "Thông tin cá nhân")}
      </h2>
      <Form {...form}>
        <form
          onSubmit={form.handleSubmit(onSubmit)}
          className="flex flex-col gap-4"
        >
          <FormField
            control={form.control}
            name="full_name"
            render={({ field }) =>
              editMode ? (
                <FormItem>
                  <FormLabel>{tx("Full name", "Họ và tên")}</FormLabel>
                  <FormControl>
                    <Input type="text" {...field} />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              ) : (
                <FormItem>
                  <FormLabel>{tx("Full name", "Họ và tên")}</FormLabel>
                  <p
                    className={cn(
                      "truncate text-sm",
                      !field.value && "text-muted-foreground",
                    )}
                  >
                    {field.value || tx("Not set", "Chưa có")}
                  </p>
                </FormItem>
              )
            }
          />

          <div className="grid gap-2">
            <Label>Email</Label>
            <p className="truncate text-sm">{currentUser?.email}</p>
            {editMode && (
              <p className="text-xs text-muted-foreground">
                {tx(
                  "Sign-in email cannot be changed here.",
                  "Email đăng nhập không thể tự thay đổi.",
                )}
              </p>
            )}
          </div>

          <div className="flex gap-2 pt-1">
            {editMode ? (
              <>
                <LoadingButton
                  type="submit"
                  loading={mutation.isPending}
                  disabled={!form.formState.isDirty}
                >
                  {t("common.save")}
                </LoadingButton>
                <Button
                  type="button"
                  variant="outline"
                  onClick={onCancel}
                  disabled={mutation.isPending}
                >
                  {t("common.cancel")}
                </Button>
              </>
            ) : (
              <Button type="button" onClick={toggleEditMode}>
                {t("common.edit")}
              </Button>
            )}
          </div>
        </form>
      </Form>
    </div>
  )
}

export default UserInformation
