import { createFileRoute } from "@tanstack/react-router"

import { PageHeader } from "@/components/Common/PageHeader"
import ChangePassword from "@/components/UserSettings/ChangePassword"
import DeleteAccount from "@/components/UserSettings/DeleteAccount"
import UserInformation from "@/components/UserSettings/UserInformation"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import useAuth from "@/hooks/useAuth"
import { tx as txLocale, useI18n } from "@/lib/i18n"

export const Route = createFileRoute("/_layout/settings")({
  component: UserSettings,
  head: () => ({
    meta: [
      {
        title: txLocale("Settings · Adap SOC", "Cài đặt · Adap SOC"),
      },
    ],
  }),
})

function ProfileSkeleton() {
  const { tx } = useI18n()
  return (
    <div className="flex flex-col gap-5">
      <h2 className="text-base font-medium">
        {tx("Personal details", "Thông tin cá nhân")}
      </h2>
      <div className="flex flex-col gap-4">
        <div className="grid gap-2">
          <span className="text-sm leading-none font-medium">
            {tx("Full name", "Họ và tên")}
          </span>
          <Skeleton className="h-5 w-44" />
        </div>
        <div className="grid gap-2">
          <span className="text-sm leading-none font-medium">Email</span>
          <Skeleton className="h-5 w-56" />
        </div>
        <div className="flex gap-2 pt-1">
          <Skeleton className="h-9 w-16 rounded-md" />
        </div>
      </div>
    </div>
  )
}

function UserSettings() {
  const { tx } = useI18n()
  const { user: currentUser } = useAuth()
  const tabsConfig = [
    {
      value: "my-profile",
      title: tx("Profile", "Hồ sơ"),
      component: UserInformation,
    },
    {
      value: "password",
      title: tx("Password", "Mật khẩu"),
      component: ChangePassword,
    },
    {
      value: "danger-zone",
      title: tx("Delete account", "Xoá tài khoản"),
      component: DeleteAccount,
    },
  ]
  // A staff account is not deleted by its owner (the API refuses it).
  const finalTabs =
    currentUser?.role === "reviewer" ? tabsConfig.slice(0, 2) : tabsConfig

  return (
    <div className="@container mx-auto flex w-full max-w-5xl flex-col">
      <PageHeader
        title={tx("Settings", "Cài đặt")}
        description={tx(
          "Manage your profile and password.",
          "Hồ sơ và mật khẩu của bạn.",
        )}
      />

      <Tabs
        defaultValue="my-profile"
        orientation="vertical"
        className="grid items-start gap-8 @2xl:grid-cols-[12rem_minmax(0,1fr)]"
      >
        <TabsList
          variant="line"
          className="h-fit w-full flex-col items-stretch gap-0.5 border-0"
        >
          {finalTabs.map((tab) => (
            <TabsTrigger
              key={tab.value}
              value={tab.value}
              className="h-8 justify-start rounded-md! px-3! after:hidden hover:bg-accent data-[state=active]:bg-accent!"
            >
              {tab.title}
            </TabsTrigger>
          ))}
        </TabsList>
        {finalTabs.map((tab) => (
          <TabsContent
            key={tab.value}
            value={tab.value}
            className="max-w-xl rounded-lg border bg-card p-6"
          >
            {tab.value === "my-profile" && !currentUser ? (
              <ProfileSkeleton />
            ) : (
              <tab.component />
            )}
          </TabsContent>
        ))}
      </Tabs>
    </div>
  )
}
