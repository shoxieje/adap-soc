import { ArrowUp } from "lucide-react"
import { type FormEvent, useId } from "react"

import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { useI18n } from "@/lib/i18n"

export const MAX_QUERY_LENGTH = 2000

/**
 * Accessible question input for the reviewer assistant:
 * - Explicit visually hidden label bound via `for`/`id`
 * - Enter submits, Shift+Enter inserts a newline, Vietnamese IME composition is respected
 * - Remains focusable while waiting so keyboard focus never drops to `<body>`
 */
export function AssistantComposer({
  draft,
  onChange,
  onSend,
  busy,
  roomy = false,
  autoFocus = false,
  inputRef,
}: {
  draft: string
  onChange: (value: string) => void
  onSend: () => void
  busy: boolean
  roomy?: boolean
  autoFocus?: boolean
  inputRef?: React.Ref<HTMLTextAreaElement>
}) {
  const { tx } = useI18n()
  const inputId = useId()
  const ready = draft.trim().length > 0 && !busy

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    if (ready) onSend()
  }

  return (
    <form onSubmit={handleSubmit} className="w-full">
      <div className="rounded-2xl border bg-card p-2 pl-4 shadow-xs transition-[border-color,box-shadow] focus-within:border-foreground/20 focus-within:shadow-sm">
        <label htmlFor={inputId} className="sr-only">
          {tx("Question for AML Assistant", "Câu hỏi cho Trợ lý AML")}
        </label>
        <div className={roomy ? "flex flex-col gap-1" : "flex items-end gap-2"}>
          <Textarea
            id={inputId}
            ref={inputRef}
            autoFocus={autoFocus}
            rows={roomy ? 2 : 1}
            value={draft}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault()
                if (ready) onSend()
              }
            }}
            placeholder={tx(
              "Ask about alerts, trends, AML rules, or regulations…",
              "Hỏi về cảnh báo, xu hướng, quy chuẩn AML hoặc văn bản PCRT…",
            )}
            className={
              roomy
                ? "max-h-48 min-h-[64px] w-full resize-none border-0 bg-transparent p-0 pt-2 pr-2 text-sm shadow-none focus-visible:ring-0 dark:bg-transparent"
                : "max-h-48 min-h-[36px] flex-1 resize-none border-0 bg-transparent p-0 py-2 text-sm shadow-none focus-visible:ring-0 dark:bg-transparent"
            }
            maxLength={MAX_QUERY_LENGTH}
          />
          <div
            className={
              roomy ? "flex items-center justify-between gap-2" : "shrink-0"
            }
          >
            {roomy && (
              <span className="text-xs text-muted-foreground">
                {tx(
                  "Enter to send · Shift+Enter for new line",
                  "Enter để gửi · Shift+Enter xuống dòng",
                )}
              </span>
            )}
            <Button
              type="submit"
              size="icon"
              className="size-8 rounded-full"
              disabled={!ready}
              aria-label={tx("Send question", "Gửi câu hỏi")}
            >
              <ArrowUp aria-hidden="true" className="size-4" />
            </Button>
          </div>
        </div>
      </div>
    </form>
  )
}
