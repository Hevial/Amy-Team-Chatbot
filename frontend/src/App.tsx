import * as React from "react"
import { Moon, SquarePen, Sun } from "lucide-react"

import { AmyMascot, type MascotState } from "@/components/amy-mascot"
import {
  AssistantMessageView,
  UserMessageView,
} from "@/components/chat-message"
import { PromptInput, PromptSuggestions } from "@/components/prompt-input"
import { useTheme } from "@/components/theme-provider"
import { Button } from "@/components/ui/button"
import {
  MessageScroller,
  MessageScrollerButton,
  MessageScrollerContent,
  MessageScrollerItem,
  MessageScrollerProvider,
  MessageScrollerViewport,
} from "@/components/ui/message-scroller"
import { Aurora, WelcomeScreen } from "@/components/welcome-screen"
import { useChat, type SendOptions } from "@/hooks/use-chat"
import { useSpeech } from "@/hooks/use-speech"
import { getHealth } from "@/lib/api"

function useIsDark() {
  const { theme } = useTheme()
  if (theme !== "system") return theme === "dark"
  return window.matchMedia("(prefers-color-scheme: dark)").matches
}

export function App() {
  const chat = useChat()
  const speech = useSpeech()
  const { setTheme } = useTheme()
  const isDark = useIsDark()
  const [options, setOptions] = React.useState<SendOptions>({
    deepSearch: false,
    webSearch: false,
  })
  const [features, setFeatures] = React.useState({
    tts: false,
    webSearch: false,
  })

  React.useEffect(() => {
    getHealth()
      .then((health) =>
        setFeatures({
          tts: health.tts_enabled,
          webSearch: health.google_search_enabled,
        })
      )
      .catch(() => {
        // Without the health check, keep the optional features hidden.
      })
  }, [])

  const isEmpty = chat.messages.length === 0

  // The mascot up top is Amy's live presence: it thinks while an answer is
  // on its way and talks while one is read aloud.
  const lastMessage = chat.messages.at(-1)
  let mascot: MascotState = "idle"
  if (lastMessage?.role === "assistant" && lastMessage.status === "waiting")
    mascot = "thinking"
  else if (speech.status === "playing") mascot = "talking"

  const send = (question: string) =>
    chat.send(question, {
      deepSearch: options.deepSearch,
      webSearch: features.webSearch && options.webSearch,
    })

  const inputRef = React.useRef<HTMLTextAreaElement>(null)

  const newChat = () => {
    speech.stop()
    chat.reset()
    // The button goes away with the chat: keep focus where the next
    // question is written instead of losing it to the page.
    inputRef.current?.focus()
  }

  return (
    <div className="relative flex h-dvh w-full flex-col overflow-hidden bg-background">
      {isEmpty && <Aurora />}

      {/* Floats over the page: the chat scrolls underneath, up to the top. */}
      <header className="pointer-events-none absolute inset-x-0 top-0 z-10 flex items-center justify-between px-4 py-3 *:pointer-events-auto md:px-6">
        <div className="size-10">
          {!isEmpty && (
            <AmyMascot
              state={mascot}
              className="size-10 animate-in duration-500 fade-in"
            />
          )}
        </div>
        {/* Round floating controls, as tall as the mascot on the left. New
            chat keeps its label, since the icon alone is not clear enough,
            and only shows once there is a chat to clear. */}
        <div className="flex items-center gap-2">
          <Button
            variant="floating"
            size="icon-xl"
            onClick={() => setTheme(isDark ? "light" : "dark")}
            aria-label="Toggle theme"
            title="Toggle theme"
          >
            {isDark ? <Sun /> : <Moon />}
          </Button>
          {!isEmpty && (
            <Button
              variant="floating"
              size="xl"
              onClick={newChat}
              className="animate-in duration-500 fade-in"
            >
              <SquarePen data-icon="inline-start" />
              New chat
            </Button>
          )}
        </div>
      </header>

      <main className="relative flex min-h-0 w-full flex-1 flex-col items-center">
        {isEmpty ? (
          <WelcomeScreen />
        ) : (
          <MessageScrollerProvider autoScroll>
            <MessageScroller className="flex-1">
              {/* Once scrolled, the text fades out before it reaches the
                  floating header instead of running under it. */}
              <MessageScrollerViewport className="[--scroll-fade-t-size:4.5rem]">
                <MessageScrollerContent className="mx-auto w-full max-w-3xl px-4 pt-18 pb-8">
                  {chat.messages.map((message) =>
                    message.role === "user" ? (
                      <MessageScrollerItem
                        key={message.id}
                        messageId={message.id}
                        scrollAnchor
                      >
                        <UserMessageView text={message.text} />
                      </MessageScrollerItem>
                    ) : (
                      <MessageScrollerItem
                        key={message.id}
                        messageId={message.id}
                      >
                        <AssistantMessageView
                          message={message}
                          speech={
                            features.tts
                              ? {
                                  status:
                                    message.id === speech.activeId
                                      ? speech.status
                                      : "idle",
                                  error:
                                    speech.error?.id === message.id
                                      ? speech.error.message
                                      : undefined,
                                  onToggle: () =>
                                    speech.toggle(message.id, message.text),
                                }
                              : undefined
                          }
                        />
                      </MessageScrollerItem>
                    )
                  )}
                </MessageScrollerContent>
              </MessageScrollerViewport>
              <MessageScrollerButton />
            </MessageScroller>
          </MessageScrollerProvider>
        )}

        <div className="flex w-full max-w-3xl shrink-0 flex-col gap-3 px-4 pt-2 pb-4">
          {isEmpty && <PromptSuggestions onPick={send} />}
          <PromptInput
            inputRef={inputRef}
            options={options}
            onOptionsChange={setOptions}
            webSearchAvailable={features.webSearch}
            isBusy={chat.isBusy}
            onSend={send}
            onStop={chat.stop}
          />
          <p className="text-center text-xs text-muted-foreground">
            Amy can make mistakes. Consider verifying critical information.
            {features.tts && (
              <>
                {" Voice by "}
                <a
                  href="https://elevenlabs.io"
                  target="_blank"
                  rel="noreferrer"
                  className="underline underline-offset-2 hover:text-foreground"
                >
                  ElevenLabs
                </a>
              </>
            )}
          </p>
        </div>
      </main>
    </div>
  )
}

export default App
