import { ArrowUp } from "lucide-react"
import { type FormEvent, useId } from "react"

import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"

export const MAX_QUERY_LENGTH = 2000

/**
 * Accessible question input for the reviewer copilot:
 * - Explicit visually hidden label bound via `for`/`id`
 * - Enter submits, Shift+Enter inserts a newline, Vietnamese IME composition is respected
 * - Remains focusable while waiting so keyboard focus never drops to `<body>`
 */
export function CopilotComposer({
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
  const inputId = useId()
  const ready = draft.trim().length > 0 && !busy

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    if (ready) onSend()
  }

  return (
    <form data-tour="copilot" onSubmit={handleSubmit} className="w-full">
      <div className="rounded-xl border bg-card p-2 pl-3.5 transition-colors focus-within:border-foreground/25">
        <label htmlFor={inputId} className="sr-only">
          Câu hỏi cho Trợ lý AML
        </label>
        <div className={roomy ? "flex flex-col gap-2" : "flex items-end gap-2"}>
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
            placeholder="Hỏi về cảnh báo, xu hướng, quy chuẩn AML hoặc văn bản PCRT..."
            className={
              roomy
                ? "max-h-48 min-h-[60px] w-full resize-none border-0 bg-transparent p-0 pt-1 text-sm shadow-none focus-visible:ring-0"
                : "max-h-48 min-h-[36px] flex-1 resize-none border-0 bg-transparent p-0 py-1.5 text-sm shadow-none focus-visible:ring-0"
            }
            maxLength={MAX_QUERY_LENGTH}
          />
          <div className={roomy ? "flex justify-end" : "shrink-0"}>
            <Button
              type="submit"
              size="icon"
              className="size-8"
              disabled={!ready}
              aria-label="Gửi câu hỏi"
            >
              <ArrowUp aria-hidden="true" className="size-4" />
            </Button>
          </div>
        </div>
      </div>
    </form>
  )
}
