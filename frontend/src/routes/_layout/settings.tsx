import { createFileRoute } from "@tanstack/react-router"

import { PageHeader } from "@/components/Common/PageHeader"
import ChangePassword from "@/components/UserSettings/ChangePassword"
import DeleteAccount from "@/components/UserSettings/DeleteAccount"
import UserInformation from "@/components/UserSettings/UserInformation"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import useAuth from "@/hooks/useAuth"

const tabsConfig = [
  { value: "my-profile", title: "Profile", component: UserInformation },
  { value: "password", title: "Password", component: ChangePassword },
  { value: "danger-zone", title: "Delete account", component: DeleteAccount },
]

export const Route = createFileRoute("/_layout/settings")({
  component: UserSettings,
  head: () => ({
    meta: [
      {
        title: "Settings · Agentic eKYC",
      },
    ],
  }),
})

function ProfileSkeleton() {
  return (
    <div className="flex flex-col gap-5">
      <h2 className="text-base font-medium">User Information</h2>
      <div className="flex flex-col gap-4">
        <div className="grid gap-2">
          <span className="text-sm leading-none font-medium">Full name</span>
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
  const { user: currentUser } = useAuth()
  // A staff account is not deleted by its owner (the API refuses it).
  const finalTabs =
    currentUser?.role === "reviewer" ? tabsConfig.slice(0, 2) : tabsConfig

  return (
    <div className="@container mx-auto flex w-full max-w-5xl flex-col">
      <PageHeader title="Settings" description="Your profile and password." />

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
