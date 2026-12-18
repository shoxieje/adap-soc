import { useMutation } from "@tanstack/react-query"
import { Check, Copy, ThumbsDown, ThumbsUp } from "lucide-react"
import { useId, useState } from "react"

import { sendChatFeedback } from "@/api/ekyc"
import type { ChatResponse } from "@/client"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { useI18n } from "@/lib/i18n"
import type { ChatFeedbackRating } from "./assistantState"

/** Per-answer actions: copy, and feedback thumbs + note (rolled back on save error). */
export function AssistantTurnActions({
  content,
  response,
  feedback,
  onSaved,
}: {
  content: string
  response: ChatResponse
  feedback?: { rating: ChatFeedbackRating; comment: string }
  onSaved: (rating: ChatFeedbackRating, comment: string) => void
}) {
  const { t, tx } = useI18n()
  const noteId = useId()
  const [copied, setCopied] = useState(false)
  const [copyError, setCopyError] = useState(false)
  const [showNote, setShowNote] = useState(false)
  const [comment, setComment] = useState(feedback?.comment ?? "")
  const [saveError, setSaveError] = useState(false)

  const savedRating = feedback?.rating ?? null

  const feedbackMutation = useMutation({
    mutationFn: sendChatFeedback,
    onSuccess: (res, vars) => {
      if (res.saved) {
        setSaveError(false)
        onSaved(vars.rating, vars.comment ?? "")
        setShowNote(false)
      } else {
        setSaveError(true)
      }
    },
    onError: () => {
      setSaveError(true)
    },
  })
  const activeRating = feedbackMutation.isPending
    ? feedbackMutation.variables.rating
    : savedRating

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(content)
      setCopyError(false)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      setCopyError(true)
    }
  }

  const rate = (next: ChatFeedbackRating) => {
    setSaveError(false)
    feedbackMutation.mutate({
      message_id: response.message_id,
      rating: next,
      comment: comment.trim() || null,
    })
  }

  const submitNote = () => {
    if (!savedRating) return
    setSaveError(false)
    feedbackMutation.mutate({
      message_id: response.message_id,
      rating: savedRating,
      comment: comment.trim() || null,
    })
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="-ml-1.5 flex flex-wrap items-center gap-0.5 text-muted-foreground">
        <Button
          type="button"
          size="icon"
          variant="ghost"
          className="size-7 hover:text-foreground"
          aria-label={
            copied
              ? tx("Copied", "Đã sao chép")
              : tx("Copy answer", "Sao chép nội dung")
          }
          title={copied ? tx("Copied", "Đã sao chép") : tx("Copy", "Sao chép")}
          onClick={handleCopy}
        >
          {copied ? (
            <Check aria-hidden="true" className="size-3.5" />
          ) : (
            <Copy aria-hidden="true" className="size-3.5" />
          )}
        </Button>

        <Button
          type="button"
          size="icon"
          variant={activeRating === "up" ? "secondary" : "ghost"}
          className="size-7 hover:text-foreground"
          aria-label={tx("Helpful", "Hữu ích")}
          aria-pressed={activeRating === "up"}
          title={tx("Helpful", "Hữu ích")}
          disabled={feedbackMutation.isPending}
          onClick={() => rate("up")}
        >
          <ThumbsUp aria-hidden="true" className="size-3.5" />
        </Button>

        <Button
          type="button"
          size="icon"
          variant={activeRating === "down" ? "secondary" : "ghost"}
          className="size-7 hover:text-foreground"
          aria-label={tx("Not accurate", "Chưa chính xác")}
          aria-pressed={activeRating === "down"}
          title={tx("Not accurate", "Chưa chính xác")}
          disabled={feedbackMutation.isPending}
          onClick={() => rate("down")}
        >
          <ThumbsDown aria-hidden="true" className="size-3.5" />
        </Button>

        {feedback && (
          <span className="ml-1.5 inline-flex items-center gap-2 text-xs text-muted-foreground">
            {!saveError && !feedbackMutation.isPending && (
              <span>{tx("Saved", "Đã lưu")}</span>
            )}
            <button
              type="button"
              onClick={() => setShowNote((v) => !v)}
              className="underline underline-offset-4 hover:text-foreground"
            >
              {feedback.comment
                ? tx("Edit note", "Sửa ghi chú")
                : tx("Add note", "Thêm ghi chú")}
            </button>
          </span>
        )}

        {saveError && (
          <span role="alert" className="ml-1.5 text-xs text-destructive">
            {tx("Could not save feedback", "Chưa lưu được đánh giá")}
          </span>
        )}

        {copyError && (
          <span role="alert" className="ml-1.5 text-xs text-destructive">
            {tx("Could not copy", "Không sao chép được")}
          </span>
        )}
      </div>

      {showNote && savedRating && (
        <div className="flex flex-col gap-2 rounded-md border bg-card p-3">
          <label htmlFor={noteId} className="sr-only">
            {tx("Feedback note", "Ghi chú cho đánh giá")}
          </label>
          <Textarea
            id={noteId}
            rows={2}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder={tx(
              "Add a note for this feedback...",
              "Ghi chú thêm cho đánh giá này...",
            )}
            className="min-h-[52px] resize-none text-xs"
            maxLength={1000}
          />
          <div className="flex justify-end gap-1.5">
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="h-7 text-xs"
              onClick={() => setShowNote(false)}
            >
              {t("common.close")}
            </Button>
            <Button
              type="button"
              size="sm"
              className="h-7 text-xs"
              disabled={feedbackMutation.isPending}
              onClick={submitNote}
            >
              {tx("Save note", "Lưu ghi chú")}
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
