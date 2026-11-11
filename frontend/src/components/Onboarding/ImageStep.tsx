import { Upload } from "lucide-react"
import { useId } from "react"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"

interface ImageStepProps {
  title: string
  hint: string
  capture: "user" | "environment" // which phone camera the file picker opens
  image: string | undefined // object URL of the chosen file
  retakeGuidance: string | null
  onPick: (file: File) => void
  onBack: () => void
  onNext: () => void
}

export function ImageStep({
  title,
  hint,
  capture,
  image,
  retakeGuidance,
  onPick,
  onBack,
  onNext,
}: ImageStepProps) {
  const inputId = useId()

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h2 className="text-lg font-semibold">{title}</h2>
        <p className="text-sm text-muted-foreground">{hint}</p>
      </div>

      {retakeGuidance && (
        <Alert>
          <AlertTitle>Please take the photo again</AlertTitle>
          <AlertDescription>{retakeGuidance}</AlertDescription>
        </Alert>
      )}

      <label
        htmlFor={inputId}
        className="flex aspect-[3/2] cursor-pointer items-center justify-center overflow-hidden rounded-lg border-2 border-dashed bg-muted/40 hover:bg-muted"
      >
        {image ? (
          <img
            src={image}
            alt={title}
            className="h-full w-full object-contain"
          />
        ) : (
          <span className="flex flex-col items-center gap-2 text-sm text-muted-foreground">
            <Upload className="size-6" />
            Choose or take a photo
          </span>
        )}
      </label>
      <input
        id={inputId}
        type="file"
        accept="image/*"
        capture={capture}
        className="sr-only"
        onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) onPick(file)
          e.target.value = ""
        }}
      />

      <div className="flex justify-between">
        <Button variant="outline" onClick={onBack}>
          Back
        </Button>
        <Button onClick={onNext} disabled={!image}>
          Continue
        </Button>
      </div>
    </div>
  )
}
