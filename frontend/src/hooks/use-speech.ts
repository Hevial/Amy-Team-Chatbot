import * as React from "react"

import { synthesizeSpeech } from "@/lib/api"

export type SpeechStatus = "idle" | "loading" | "playing"

/**
 * Reads chat messages aloud, one at a time.
 *
 * `toggle(id, text)` starts reading a message, or stops it if it is the one
 * already loading or playing. Starting a message stops any other.
 */
export function useSpeech() {
  const [activeId, setActiveId] = React.useState<string | null>(null)
  const [status, setStatus] = React.useState<SpeechStatus>("idle")
  const [error, setError] = React.useState<{
    id: string
    message: string
  } | null>(null)

  // Refs, not state: the page does not need to re-render when these change.
  const audioRef = React.useRef<HTMLAudioElement | null>(null)
  const urlRef = React.useRef<string | null>(null)
  const abortRef = React.useRef<AbortController | null>(null)

  const stop = React.useCallback(() => {
    // Cancel the request in flight, so a late answer can't start playing.
    abortRef.current?.abort()
    abortRef.current = null

    if (audioRef.current) {
      audioRef.current.onended = null
      audioRef.current.pause()
      audioRef.current = null
    }

    // Free the memory held by the audio file.
    if (urlRef.current) {
      URL.revokeObjectURL(urlRef.current)
      urlRef.current = null
    }

    setActiveId(null)
    setStatus("idle")
  }, [])

  const toggle = React.useCallback(
    async (id: string, text: string) => {
      // activeId is only set while loading or playing: a second click stops.
      if (id === activeId) {
        stop()
        return
      }
      stop()

      const controller = new AbortController()
      abortRef.current = controller
      setActiveId(id)
      setStatus("loading")
      setError(null)

      try {
        const blob = await synthesizeSpeech(text, controller.signal)
        // After every await the user may have clicked elsewhere: if so, give up.
        if (controller.signal.aborted) return

        const url = URL.createObjectURL(blob)
        urlRef.current = url
        const audio = new Audio(url)
        audio.onended = stop
        audioRef.current = audio

        await audio.play()
        if (controller.signal.aborted) return
        setStatus("playing")
      } catch (err) {
        // Cancelled on purpose (another message, or stop): not an error.
        if (controller.signal.aborted) return
        setError({
          id,
          message:
            err instanceof Error ? err.message : "Could not play the audio.",
        })
        stop()
      }
    },
    [activeId, stop]
  )

  // Stop the audio when the component using the hook goes away.
  React.useEffect(() => stop, [stop])

  return { activeId, status, error, toggle, stop }
}
