import * as React from "react"
import ReactMarkdown from "react-markdown"
import remarkGfm from "remark-gfm"
import remarkMath from "remark-math"
import rehypeKatex from "rehype-katex"
import "katex/dist/katex.min.css"
import { askQuestion, type QueryResponse } from "./lib/api"
import {
  MessageScrollerProvider,
  MessageScroller,
  MessageScrollerViewport,
  MessageScrollerContent,
  MessageScrollerItem,
  MessageScrollerButton,
} from "./components/ui/message-scroller"
import { Message, MessageContent, MessageGroup } from "./components/ui/message"
import { Bubble, BubbleContent } from "./components/ui/bubble"
import { Textarea } from "./components/ui/textarea"
import { Button } from "./components/ui/button"
import {
  SendHorizontal,
  Sparkles,
  FileText,
  Lightbulb,
  Moon,
  Sun,
  Plus,
  Globe,
  Brain,
} from "lucide-react"
import { AmyLogo } from "./components/AmyLogo"
import { SpeakButton } from "./components/speak-button"
import { useSpeech } from "./hooks/use-speech"
import { getHealth } from "./lib/api"

type ChatMessage = {
  id: string
  role: "user" | "bot"
  content: string
  isTyping?: boolean
  sources?: QueryResponse["sources"]
  isError?: boolean
}

const SUGGESTIONS = [
  {
    icon: <Sparkles className="size-4" />,
    text: "What is the overall strategy?",
  },
  {
    icon: <FileText className="size-4" />,
    text: "Summarize the latest patch notes.",
  },
  {
    icon: <Lightbulb className="size-4" />,
    text: "How can we improve our mid-game?",
  },
]

export function App() {
  const [messages, setMessages] = React.useState<ChatMessage[]>([])
  const [inputValue, setInputValue] = React.useState("")
  const [isPending, setIsPending] = React.useState(false)
  const [theme, setTheme] = React.useState<"light" | "dark">("dark")
  const [enableGoogleSearch, setEnableGoogleSearch] = React.useState(false)
  const [enableDeepSearch, setEnableDeepSearch] = React.useState(false)
  const messagesEndRef = React.useRef<HTMLDivElement>(null)
  const [ttsEnabled, setTtsEnabled] = React.useState(false)
  const speech = useSpeech()

  React.useEffect(() => {
    getHealth()
      .then((health) => {
        setTtsEnabled(health.tts_enabled)
      })
      .catch(() => {
        // Ignore health check errors
      })
  }, [])

  React.useEffect(() => {
    if (theme === "dark") {
      document.documentElement.classList.add("dark")
    } else {
      document.documentElement.classList.remove("dark")
    }
  }, [theme])

  React.useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" })
  }, [messages])

  const handleResetChat = () => {
    speech.stop()
    setMessages([])
  }

  const toggleTheme = () => {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"))
  }

  const handleSend = async (content: string) => {
    if (!content.trim() || isPending) return

    const userMessage: ChatMessage = {
      id: Date.now().toString(),
      role: "user",
      content: content.trim(),
    }

    setMessages((prev) => [...prev, userMessage])
    setInputValue("")
    setIsPending(true)

    try {
      const typingId = (Date.now() + 1).toString()
      setMessages((prev) => [
        ...prev,
        { id: typingId, role: "bot", content: "", isTyping: true },
      ])

      const response = await askQuestion({
        question: content.trim(),
        enable_google_search: enableGoogleSearch,
        top_k: enableDeepSearch ? 15 : undefined,
      })

      setMessages((prev) =>
        prev.map((m) =>
          m.id === typingId
            ? {
                ...m,
                content: response.answer,
                isTyping: false,
                sources: response.sources,
              }
            : m
        )
      )
    } catch (error) {
      setMessages((prev) => {
        const newMessages = [...prev]
        const last = newMessages[newMessages.length - 1]
        if (last && last.isTyping) {
          const message =
            error instanceof Error && error.message
              ? error.message
              : "Failed to fetch response."
          last.content = `Error: ${message}`
          last.isTyping = false
          last.isError = true
        }
        return newMessages
      })
    } finally {
      setIsPending(false)
    }
  }

  const handleSubmit = (e?: React.SyntheticEvent) => {
    e?.preventDefault()
    handleSend(inputValue)
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault()
      handleSubmit()
    }
  }

  return (
    <div className="relative flex h-dvh w-full flex-col bg-background font-sans selection:bg-primary/20">
      <header
        className={`absolute top-0 right-0 left-0 z-50 flex items-center justify-between p-4 transition-all duration-500 md:px-8 md:py-6 ${
          messages.length > 0
            ? "border-b border-border/50 bg-background/90 shadow-sm backdrop-blur-md lg:border-transparent lg:bg-transparent lg:shadow-none lg:backdrop-blur-none"
            : "bg-transparent"
        }`}
      >
        <div className="pointer-events-none flex items-center gap-2.5">
          {messages.length > 0 && (
            <div className="animate-in duration-500 fade-in">
              <AmyLogo className="size-8 text-chart-4" />
            </div>
          )}
        </div>

        <div className="flex animate-in items-center gap-2 duration-500 fade-in">
          <Button
            variant="ghost"
            size="icon"
            onClick={toggleTheme}
            className="rounded-full text-muted-foreground transition-all hover:text-foreground"
            title="Toggle Theme"
          >
            {theme === "dark" ? (
              <Sun className="size-5 animate-in duration-300 zoom-in-50 spin-in-90" />
            ) : (
              <Moon className="size-5 animate-in duration-300 zoom-in-50 -spin-in-90" />
            )}
          </Button>
          <Button
            variant="default"
            onClick={handleResetChat}
            className="h-10 gap-1.5 rounded-full px-4 font-medium shadow-sm"
          >
            <Plus className="size-4" />
            <span>New Chat</span>
          </Button>
        </div>
      </header>

      <main className="flex min-h-0 w-full flex-1 flex-col items-center">
        {messages.length === 0 ? (
          <div className="relative flex w-full max-w-3xl flex-1 animate-in flex-col items-center justify-center gap-8 px-4 pt-18 duration-700 ease-out fade-in slide-in-from-bottom-8">
            <div className="pointer-events-none absolute bottom-1/3 left-1/2 h-64 w-full max-w-3xl -translate-x-1/2 rounded-[100%] bg-chart-3/20 blur-[125px]" />

            <div className="flex flex-col items-center gap-4 text-center">
              <AmyLogo className="size-16" />
              <h1 className="animate-gradient-text bg-linear-to-r from-primary via-chart-2 to-primary bg-clip-text pb-1 text-4xl font-bold tracking-tight text-transparent drop-shadow-sm md:text-5xl">
                Hi, I'm Amy
              </h1>
              <p className="max-w-md text-lg text-muted-foreground">
                Your AI Assistant Coach. How can I help you and the team today?
              </p>
            </div>

            <div className="mt-4 flex w-full max-w-2xl flex-wrap justify-center gap-3">
              {SUGGESTIONS.map((s, i) => (
                <Button
                  key={i}
                  onClick={() => handleSend(s.text)}
                  variant={"outline"}
                  size="2xl"
                >
                  {s.icon}
                  {s.text}
                </Button>
              ))}
            </div>
          </div>
        ) : (
          <MessageScrollerProvider>
            <MessageScroller className="w-full flex-1">
              <MessageScrollerViewport>
                <MessageScrollerContent className="mx-auto w-full max-w-3xl px-4 pt-20 pb-8">
                  <MessageGroup>
                    {messages.map((message) => (
                      <MessageScrollerItem key={message.id}>
                        <Message
                          align={message.role === "user" ? "end" : "start"}
                          className="mb-6"
                        >
                          <MessageContent
                            className={
                              message.role === "user" ? "" : "w-full max-w-full"
                            }
                          >
                            {message.isTyping ? (
                              <div className="mt-2 flex w-full items-center gap-3 py-2">
                                <AmyLogo className="size-5 animate-pulse text-chart-4" />
                                <span className="animate-pulse text-sm font-medium tracking-wide text-muted-foreground">
                                  Thinking...
                                </span>
                              </div>
                            ) : message.role === "user" ? (
                              <Bubble
                                variant="default"
                                className="max-w-[80%] rounded-2xl"
                              >
                                <BubbleContent className="px-5 py-3 text-[15px]">
                                  {message.content}
                                </BubbleContent>
                              </Bubble>
                            ) : (
                              <Bubble
                                variant="ghost"
                                className="w-full max-w-full"
                              >
                                <BubbleContent className="w-full max-w-full">
                                  <div className="prose prose-sm w-full max-w-none text-foreground md:prose-base dark:prose-invert prose-p:leading-relaxed prose-pre:p-0">
                                    <ReactMarkdown
                                      remarkPlugins={[remarkGfm, remarkMath]}
                                      rehypePlugins={[rehypeKatex]}
                                    >
                                      {message.content}
                                    </ReactMarkdown>
                                  </div>
                                  {message.sources &&
                                    message.sources.length > 0 && (
                                      <div className="mt-4 flex flex-wrap gap-2">
                                        {message.sources.map((s, i) => (
                                          <span
                                            key={i}
                                            className="rounded-md border border-border/50 bg-muted/50 px-2 py-1 text-xs text-muted-foreground"
                                          >
                                            {s.title || s.file_name || "Source"}
                                          </span>
                                        ))}
                                      </div>
                                    )}
                                  {ttsEnabled &&
                                    !message.isError &&
                                    message.content && (
                                      <div className="mt-2 flex items-center gap-2">
                                        <SpeakButton
                                          status={
                                            message.id === speech.activeId
                                              ? speech.status
                                              : "idle"
                                          }
                                          onClick={() =>
                                            speech.toggle(
                                              message.id,
                                              message.content
                                            )
                                          }
                                        />
                                        {speech.error?.id === message.id && (
                                          <span className="text-xs text-destructive">
                                            {speech.error.message}
                                          </span>
                                        )}
                                      </div>
                                    )}
                                </BubbleContent>
                              </Bubble>
                            )}
                          </MessageContent>
                        </Message>
                      </MessageScrollerItem>
                    ))}
                    <div ref={messagesEndRef} className="h-px w-full" />
                  </MessageGroup>
                </MessageScrollerContent>
              </MessageScrollerViewport>
              <MessageScrollerButton />
            </MessageScroller>
          </MessageScrollerProvider>
        )}

        <div className="w-full max-w-3xl shrink-0 px-4 pt-2 pb-6">
          <form
            onSubmit={handleSubmit}
            className="relative flex w-full flex-col gap-2 rounded-3xl border bg-card p-2 shadow-sm focus-within:ring-1 focus-within:ring-ring"
          >
            <Textarea
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask Amy anything..."
              className="max-h-48 min-h-13 w-full resize-none scrollbar-none border-0 bg-transparent px-4 py-3.5 text-base focus-visible:ring-0"
              rows={1}
            />
            <div className="flex items-center justify-between px-2 pb-1">
              <div className="flex items-center gap-1 pl-1 text-muted-foreground">
                <Button
                  type="button"
                  variant={enableGoogleSearch ? "outline" : "ghost"}
                  size="sm"
                  onClick={() => setEnableGoogleSearch(!enableGoogleSearch)}
                  className={`h-8 gap-2 rounded-full px-3 text-[13px] transition-all ${
                    enableGoogleSearch
                      ? "border-chart-3/40 bg-chart-3/10 text-chart-3 hover:bg-chart-3/20 hover:text-chart-3"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <Globe className="size-4" />
                  Web Search
                </Button>
                <Button
                  type="button"
                  variant={enableDeepSearch ? "outline" : "ghost"}
                  size="sm"
                  onClick={() => setEnableDeepSearch(!enableDeepSearch)}
                  className={`h-8 gap-2 rounded-full px-3 text-[13px] transition-all ${
                    enableDeepSearch
                      ? "border-chart-3/40 bg-chart-3/10 text-chart-3 hover:bg-chart-3/20 hover:text-chart-3"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <Brain className="size-4" />
                  Deep Search
                </Button>
              </div>
              <Button
                type="submit"
                size="icon"
                disabled={!inputValue.trim() || isPending}
                className="size-9 shrink-0 rounded-full"
              >
                <SendHorizontal className="size-4" />
                <span className="sr-only">Send message</span>
              </Button>
            </div>
          </form>
          <div className="mt-3 text-center text-xs text-muted-foreground/75">
            Amy can make mistakes. Consider verifying critical information.
            {ttsEnabled && (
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
          </div>
        </div>
      </main>
    </div>
  )
}

export default App
