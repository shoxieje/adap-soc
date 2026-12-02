import { useMutation } from "@tanstack/react-query"
import { Check, Copy, RotateCw, ThumbsDown, ThumbsUp } from "lucide-react"
import { useId, useState } from "react"

import { sendChatFeedback } from "@/api/ekyc"
import type { ChatFeedbackRequest, ChatResponse } from "@/client"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { CopilotSources } from "./CopilotSources"

export type ChatFeedbackRating = ChatFeedbackRequest["rating"]

export interface SavedFeedback {
  rating: ChatFeedbackRating
  comment: string
  saved: boolean
}

/** Per-answer actions: copy, optional retry, feedback thumbs + note, and citation sources. */
export function CopilotTurnActions({
  content,
  response,
  feedback,
  onRetry,
  onSaved,
}: {
  content: string
  response: ChatResponse
  feedback?: SavedFeedback
  onRetry?: () => void
  onSaved: (rating: ChatFeedbackRating, comment: string) => void
}) {
  const noteId = useId()
  const [copied, setCopied] = useState(false)
  const [copyError, setCopyError] = useState(false)
  const [showNote, setShowNote] = useState(false)
  const [comment, setComment] = useState(feedback?.comment ?? "")
  const [rating, setRating] = useState<ChatFeedbackRating | null>(
    feedback?.rating ?? null,
  )
  const [saveError, setSaveError] = useState(false)

  const feedbackMutation = useMutation({
    mutationFn: sendChatFeedback,
    onSuccess: (res, vars) => {
      if (res.saved) {
        setSaveError(false)
        onSaved(vars.rating, vars.comment ?? "")
        setShowNote(false)
      }
    },
    onError: () => {
      setSaveError(true)
    },
  })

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
    setRating(next)
    setSaveError(false)
    feedbackMutation.mutate({
      message_id: response.message_id,
      rating: next,
      comment: comment.trim() || null,
    })
  }

  const submitNote = () => {
    if (!rating) return
    setSaveError(false)
    feedbackMutation.mutate({
      message_id: response.message_id,
      rating,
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
          aria-label={copied ? "Đã sao chép" : "Sao chép nội dung"}
          title={copied ? "Đã sao chép" : "Sao chép"}
          onClick={handleCopy}
        >
          {copied ? (
            <Check aria-hidden="true" className="size-3.5" />
          ) : (
            <Copy aria-hidden="true" className="size-3.5" />
          )}
        </Button>

        {onRetry && (
          <Button
            type="button"
            size="icon"
            variant="ghost"
            className="size-7 hover:text-foreground"
            aria-label="Hỏi lại"
            title="Hỏi lại"
            onClick={onRetry}
          >
            <RotateCw aria-hidden="true" className="size-3.5" />
          </Button>
        )}

        <Button
          type="button"
          size="icon"
          variant={rating === "up" ? "secondary" : "ghost"}
          className="size-7 hover:text-foreground"
          aria-label="Hữu ích"
          aria-pressed={rating === "up"}
          title="Hữu ích"
          disabled={feedbackMutation.isPending}
          onClick={() => rate("up")}
        >
          <ThumbsUp aria-hidden="true" className="size-3.5" />
        </Button>

        <Button
          type="button"
          size="icon"
          variant={rating === "down" ? "secondary" : "ghost"}
          className="size-7 hover:text-foreground"
          aria-label="Chưa chính xác"
          aria-pressed={rating === "down"}
          title="Chưa chính xác"
          disabled={feedbackMutation.isPending}
          onClick={() => rate("down")}
        >
          <ThumbsDown aria-hidden="true" className="size-3.5" />
        </Button>

        <CopilotSources citations={response.citations} />

        {feedback?.saved && (
          <span className="ml-1.5 inline-flex items-center gap-2 text-xs text-muted-foreground">
            <span>Đã lưu</span>
            <button
              type="button"
              onClick={() => setShowNote((v) => !v)}
              className="underline underline-offset-4 hover:text-foreground"
            >
              {feedback.comment ? "Sửa ghi chú" : "Thêm ghi chú"}
            </button>
          </span>
        )}

        {saveError && (
          <span role="alert" className="ml-1.5 text-xs text-destructive">
            Chưa lưu được đánh giá
          </span>
        )}

        {copyError && (
          <span role="alert" className="ml-1.5 text-xs text-destructive">
            Không sao chép được
          </span>
        )}
      </div>

      {showNote && rating && (
        <div className="flex flex-col gap-2 rounded-md border bg-card p-3">
          <label htmlFor={noteId} className="sr-only">
            Ghi chú cho đánh giá
          </label>
          <Textarea
            id={noteId}
            rows={2}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Ghi chú thêm cho đánh giá này..."
            className="min-h-[52px] resize-none bg-background text-xs"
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
              Đóng
            </Button>
            <Button
              type="button"
              size="sm"
              className="h-7 text-xs"
              disabled={feedbackMutation.isPending}
              onClick={submitNote}
            >
              Lưu ghi chú
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
