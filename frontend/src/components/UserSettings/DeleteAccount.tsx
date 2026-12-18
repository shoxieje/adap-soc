import { useI18n } from "@/lib/i18n"
import DeleteConfirmation from "./DeleteConfirmation"

const DeleteAccount = () => {
  const { tx } = useI18n()
  return (
    <div className="flex flex-col items-start gap-1">
      <h2 className="text-base font-medium">
        {tx("Delete account", "Xoá tài khoản")}
      </h2>
      <p className="text-[13px] text-muted-foreground">
        {tx(
          "Permanently delete your account and all associated data.",
          "Xoá vĩnh viễn tài khoản và toàn bộ dữ liệu của bạn.",
        )}
      </p>
      <DeleteConfirmation />
    </div>
  )
}

export default DeleteAccount
