import DeleteConfirmation from "./DeleteConfirmation"

const DeleteAccount = () => {
  return (
    <div className="flex flex-col items-start gap-1">
      <h2 className="text-base font-medium">Xoá tài khoản</h2>
      <p className="text-[13px] text-muted-foreground">
        Xoá vĩnh viễn tài khoản và toàn bộ dữ liệu của bạn.
      </p>
      <DeleteConfirmation />
    </div>
  )
}

export default DeleteAccount
