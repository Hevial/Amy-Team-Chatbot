import * as React from "react"
import {
  ArrowUp,
  Brain,
  FileText,
  Globe,
  Lightbulb,
  Sparkles,
  Square,
} from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  InputGroup,
  InputGroupAddon,
  InputGroupButton,
  InputGroupTextarea,
} from "@/components/ui/input-group"
import { Toggle } from "@/components/ui/toggle"
import type { SendOptions } from "@/hooks/use-chat"

const SUGGESTIONS = [
  { icon: Sparkles, text: "What is the overall strategy?" },
  { icon: FileText, text: "Summarize the latest patch notes." },
  { icon: Lightbulb, text: "How can we improve our mid-game?" },
]

/** Ready-made questions, for a conversation that has not started yet. */
export function PromptSuggestions({
  onPick,
}: {
  onPick: (question: string) => void
}) {
  return (
    <div className="flex flex-wrap justify-center gap-2">
      {SUGGESTIONS.map(({ icon: Icon, text }) => (
        <Button
          key={text}
          variant="outline"
          onClick={() => onPick(text)}
          data-amy-watch
        >
          <Icon data-icon="inline-start" />
          {text}
        </Button>
      ))}
    </div>
  )
}

/**
 * Where the user writes a question. Enter sends, Shift+Enter starts a new
 * line. While an answer is being written, the send button stops it.
 */
export function PromptInput({
  options,
  onOptionsChange,
  webSearchAvailable,
  isBusy,
  onSend,
  onStop,
  inputRef,
}: {
  options: SendOptions
  onOptionsChange: (options: SendOptions) => void
  /** Web Search is offered only when the backend has it turned on. */
  webSearchAvailable: boolean
  isBusy: boolean
  onSend: (question: string) => void
  onStop: () => void
  inputRef?: React.Ref<HTMLTextAreaElement>
}) {
  const [value, setValue] = React.useState("")
  const canSend = value.trim() !== "" && !isBusy

  const send = () => {
    if (!canSend) return
    onSend(value)
    setValue("")
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        send()
      }}
    >
      <InputGroup>
        <InputGroupTextarea
          ref={inputRef}
          value={value}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={(event) => {
            // Not while an IME is composing a word (e.g. Japanese input).
            if (
              event.key === "Enter" &&
              !event.shiftKey &&
              !event.nativeEvent.isComposing
            ) {
              event.preventDefault()
              send()
            }
          }}
          placeholder="Ask Amy anything..."
          aria-label="Ask Amy"
          data-amy-watch
          className="max-h-48 min-h-12 px-4 pt-3"
          rows={1}
        />
        <InputGroupAddon align="block-end">
          <Toggle
            variant="outline"
            size="sm"
            pressed={options.deepSearch}
            onPressedChange={(deepSearch) =>
              onOptionsChange({ ...options, deepSearch })
            }
            title="Read more documents before answering"
          >
            <Brain data-icon="inline-start" />
            Deep Search
          </Toggle>
          {webSearchAvailable && (
            <Toggle
              variant="outline"
              size="sm"
              pressed={options.webSearch}
              onPressedChange={(webSearch) =>
                onOptionsChange({ ...options, webSearch })
              }
              title="Also search the web"
            >
              <Globe data-icon="inline-start" />
              Web Search
            </Toggle>
          )}
          {isBusy ? (
            <InputGroupButton
              variant="default"
              size="icon-sm"
              className="ml-auto rounded-full"
              onClick={onStop}
              aria-label="Stop answering"
              title="Stop answering"
            >
              <Square />
            </InputGroupButton>
          ) : (
            <InputGroupButton
              type="submit"
              variant="default"
              size="icon-sm"
              className="ml-auto rounded-full"
              disabled={!canSend}
              aria-label="Send"
              title="Send"
            >
              <ArrowUp />
            </InputGroupButton>
          )}
        </InputGroupAddon>
      </InputGroup>
    </form>
  )
}
