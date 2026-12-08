import { Loader2, Square, Volume2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import type { SpeechStatus } from "@/hooks/use-speech"
import type { ReactNode } from "react"

const BUTTON_STATES: Record<SpeechStatus, { label: string; icon: ReactNode }> =
  {
    idle: { label: "Read aloud", icon: <Volume2 /> },
    loading: { label: "Cancel", icon: <Loader2 className="animate-spin" /> },
    playing: { label: "Stop reading", icon: <Square /> },
  }

export function SpeakButton({
  status,
  onClick,
}: {
  status: SpeechStatus
  onClick: () => void
}) {
  const { label, icon } = BUTTON_STATES[status]
  return (
    <Button
      onClick={onClick}
      variant="ghost"
      size="icon-sm"
      aria-label={label}
      title={label}
    >
      {icon}
    </Button>
  )
}
