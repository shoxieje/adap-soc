import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useNavigate } from "@tanstack/react-router"
import { useEffect, useState } from "react"

import {
  chosenSample,
  clearSample,
  confirmFields,
  getMyAccount,
  getMyApplication,
  getMyTransactions,
  rememberCapture,
  submitApplication,
  submitForReview,
} from "@/api/ekyc"
import type { CardField } from "@/api/types"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { LoadingButton } from "@/components/ui/loading-button"
import { Spinner } from "@/components/ui/spinner"
import { useI18n } from "@/lib/i18n"
import { AutoplayBar } from "./AutoplayBar"
import { CaptureStep } from "./CaptureStep"
import { releaseCamera } from "./camera/useCamera"
import { OnboardingShell, ProgressDots, STEP_NAMES } from "./OnboardingShell"
import { SampleStep } from "./SampleStep"

// The captures are real: each card side and the liveness clip go to /captures (D-033, D-035).
// The application around them (fields read from the card, submit, outcome) goes through
// api/ekyc.ts, mocked until the onboarding API (M2) lands.

type Step = "loading" | "front" | "back" | "confirm" | "selfie" | "submitting"
const AT: Record<Step, number> = {
  loading: 0,
  front: 0,
  back: 1,
  confirm: 2,
  selfie: 3,
  submitting: 3,
}

export function Wizard() {
  const { tx } = useI18n()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const cardSteps = {
    front: {
      title: tx("Front of ID card", "Mặt trước căn cước"),
      instruction: tx(
        "Place your ID on a dark flat surface inside the frame, then tap Take photo.",
        "Đặt thẻ lên mặt phẳng tối màu, vừa trong khung, rồi bấm Chụp.",
      ),
    },
    back: {
      title: tx("Back of ID card", "Mặt sau căn cước"),
      instruction: tx(
        "Flip your ID over. Keep the QR code sharp and clear.",
        "Lật thẻ lại. Giữ mã QR rõ nét.",
      ),
    },
  }
  const [step, setStep] = useState<Step>("loading")
  // Demo: a picked sample stands in for the camera at each capture step (SampleStep).
  const [sample] = useState(chosenSample)
  const app = useQuery({
    queryKey: ["myApplication"],
    queryFn: getMyApplication,
    // Sent: ask again until the checks are done.
    refetchInterval: (q) => (q.state.data?.status === "checking" ? 800 : false),
  })

  // The camera stays open from the first card side to the face video; off when this goes.
  useEffect(() => releaseCamera, [])

  // A submitted application resumes the outcome flow. Otherwise resume at the first
  // missing capture.
  useEffect(() => {
    if (step !== "loading" || !app.isSuccess) return
    const a = app.data
    if (a && a.status !== "collecting") {
      setStep("submitting")
      return
    }
    if (!a?.captured.front) setStep("front")
    else if (!a.captured.back) setStep("back")
    else setStep("confirm")
  }, [step, app.isSuccess, app.data])

  const submit = useMutation({
    mutationFn: submitApplication,
    onSuccess: (a) => queryClient.setQueryData(["myApplication"], a),
    onError: () => setStep("selfie"),
  })
  const review = useMutation({
    mutationFn: ({
      side,
      captureId,
    }: {
      side: "front" | "back"
      captureId: string
    }) => submitForReview(side, captureId),
    onSuccess: (a) => {
      queryClient.setQueryData(["myApplication"], a)
      setStep("submitting")
    },
  })

  // Keep the checking screen up until the approved applicant's bank view is ready.
  const status = app.data?.status
  useEffect(() => {
    if (
      step !== "submitting" ||
      !status ||
      status === "collecting" ||
      status === "checking"
    )
      return
    if (status !== "verified") {
      void navigate({ to: "/home", replace: true })
      return
    }

    let active = true
    async function openBank() {
      // A request started before approval may still be returning the old empty account.
      await queryClient.cancelQueries({ queryKey: ["myAccount"] })
      if (!active) return
      await Promise.all([
        queryClient.prefetchQuery({
          queryKey: ["myAccount"],
          queryFn: getMyAccount,
        }),
        queryClient.prefetchQuery({
          queryKey: ["myTransactions"],
          queryFn: getMyTransactions,
        }),
      ])
      if (active) void navigate({ to: "/home", replace: true })
    }
    void openBank()
    return () => {
      active = false
    }
  }, [step, status, navigate, queryClient])

  // Nothing read from the card to confirm (the real API keeps OCR on the server): go on.
  const noFields = step === "confirm" && app.isSuccess && !app.data?.fields
  const hasSelfie = !!app.data?.captured.selfie
  useEffect(() => {
    if (!noFields) return
    if (hasSelfie) {
      setStep("submitting")
      submit.mutate()
    } else setStep("selfie")
  }, [noFields, hasSelfie, submit.mutate])

  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: ["myApplication"] })
  const progress = <ProgressDots at={AT[step]} of={STEP_NAMES.length} />

  if (sample && (step === "front" || step === "back")) {
    return (
      <SampleStep
        key={step}
        sample={sample}
        step={step}
        title={cardSteps[step].title}
        instruction={tx(
          "Sample photo used instead of the camera. Tap Take photo.",
          "Ảnh mẫu thay cho camera. Bấm Chụp.",
        )}
        onReview={async (captureId) => {
          await review.mutateAsync({ side: step, captureId })
        }}
        progress={progress}
        onDone={async (captureId) => {
          rememberCapture(step, captureId)
          await refresh()
          setStep(step === "front" ? "back" : "confirm")
        }}
        onBack={() => {
          if (step === "back") return setStep("front")
          clearSample() // leaving before the first capture: "Get started" opens the camera
          navigate({ to: "/home" })
        }}
      />
    )
  }

  if (sample && step === "selfie") {
    return (
      <SampleStep
        sample={sample}
        step="selfie"
        title={tx("Live check", "Khuôn mặt")}
        instruction={tx(
          "Sample video used instead of the camera. Tap Record video.",
          "Video mẫu thay cho camera. Bấm Quay video.",
        )}
        progress={progress}
        onDone={(captureId) => {
          rememberCapture("selfie", captureId)
          setStep("submitting")
          submit.mutate()
        }}
        onBack={() => setStep(app.data?.fields ? "confirm" : "back")}
      />
    )
  }

  if (step === "front" || step === "back") {
    return (
      <CaptureStep
        key={step}
        kind="card"
        side={step}
        {...cardSteps[step]}
        instruction={app.data?.message ?? cardSteps[step].instruction}
        onReview={async (captureId) => {
          await review.mutateAsync({ side: step, captureId })
        }}
        progress={progress}
        onDone={async (captureId) => {
          rememberCapture(step, captureId)
          await refresh()
          setStep(step === "front" ? "back" : "confirm")
        }}
        onBack={() =>
          step === "back" ? setStep("front") : navigate({ to: "/home" })
        }
      />
    )
  }

  if (step === "selfie") {
    return (
      <CaptureStep
        kind="selfie"
        title={tx("Live check", "Khuôn mặt")}
        progress={progress}
        onDone={(captureId) => {
          rememberCapture("selfie", captureId)
          releaseCamera()
          setStep("submitting")
          submit.mutate()
        }}
        onBack={() => setStep(app.data?.fields ? "confirm" : "back")}
      />
    )
  }

  if (step === "confirm" && app.data?.fields) {
    return (
      <ConfirmFields
        fields={app.data.fields}
        onBack={() => setStep("back")}
        onDone={() => {
          if (app.data?.captured.selfie) {
            setStep("submitting")
            submit.mutate()
          } else setStep("selfie")
        }}
      />
    )
  }

  if (step === "submitting") {
    return (
      <OnboardingShell
        at={AT.submitting}
        title={tx("Verifying your application", "Đang kiểm tra hồ sơ")}
        lede={tx(
          "This usually takes less than a minute.",
          "Thường chưa tới một phút.",
        )}
      >
        <Spinner className="size-8" />
        <AutoplayBar />
      </OnboardingShell>
    )
  }

  return (
    <OnboardingShell at={0} title="">
      <Spinner className="size-8 self-center" />
    </OnboardingShell>
  )
}

/** Wireframe kyc-04: what was read from the card, each line editable before going on. */
function ConfirmFields({
  fields,
  onBack,
  onDone,
}: {
  fields: CardField[]
  onBack: () => void
  onDone: () => void
}) {
  const { t, tx } = useI18n()
  const queryClient = useQueryClient()
  const [values, setValues] = useState(
    () =>
      Object.fromEntries(fields.map((f) => [f.key, f.value])) as Record<
        string,
        string
      >,
  )
  const save = useMutation({
    mutationFn: () =>
      confirmFields(fields.map((f) => ({ key: f.key, value: values[f.key] }))),
    onSuccess: (a) => {
      queryClient.setQueryData(["myApplication"], a)
      onDone()
    },
  })
  const empty = fields.some((f) => !values[f.key]?.trim())

  return (
    <OnboardingShell
      at={AT.confirm}
      title={tx("Review your details", "Kiểm tra thông tin")}
      lede={tx(
        "Read from your ID card. Edit anything that looks incorrect.",
        "Đọc từ căn cước của bạn. Sửa nếu có chỗ chưa đúng.",
      )}
    >
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (!empty) save.mutate()
        }}
      >
        {fields.map((f) => (
          <div key={f.key} className="grid gap-1.5">
            <Label htmlFor={`f-${f.key}`} className="text-muted-foreground">
              {f.label}
            </Label>
            <Input
              id={`f-${f.key}`}
              value={values[f.key] ?? ""}
              inputMode={f.key === "id_number" ? "numeric" : undefined}
              onChange={(e) =>
                setValues((v) => ({ ...v, [f.key]: e.target.value }))
              }
            />
          </div>
        ))}
        <div className="mt-2 flex gap-2">
          <Button type="button" variant="outline" onClick={onBack}>
            {tx("Retake", "Chụp lại")}
          </Button>
          <LoadingButton
            type="submit"
            className="flex-1"
            disabled={empty}
            loading={save.isPending}
          >
            {t("common.confirm")}
          </LoadingButton>
        </div>
      </form>
    </OnboardingShell>
  )
}
