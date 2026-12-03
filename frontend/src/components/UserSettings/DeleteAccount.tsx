import DeleteConfirmation from "./DeleteConfirmation"

const DeleteAccount = () => {
  return (
    <div className="flex flex-col items-start gap-1">
      <h2 className="text-base font-medium">Delete Account</h2>
      <p className="text-[13px] text-muted-foreground">
        Permanently delete your account and all associated data.
      </p>
      <DeleteConfirmation />
    </div>
  )
}

export default DeleteAccount
