import * as React from "react"
import ReactMarkdown, { type Components } from "react-markdown"
import rehypeKatex from "rehype-katex"
import remarkGfm from "remark-gfm"
import remarkMath from "remark-math"
import "katex/dist/katex.min.css"
import { Check, Copy } from "lucide-react"

import { AmyMascot } from "@/components/amy-mascot"
import { AnswerSources } from "@/components/answer-sources"
import { Citation } from "@/components/citation"
import { MarkdownCodeBlock } from "@/components/markdown-code-block"
import { SpeakButton } from "@/components/speak-button"
import { Bubble, BubbleContent } from "@/components/ui/bubble"
import { Button } from "@/components/ui/button"
import { Message, MessageContent, MessageFooter } from "@/components/ui/message"
import { Trace, TraceLine, TraceTitle } from "@/components/ui/trace"
import { TypingIndicator } from "@/components/ui/typing-indicator"
import type { AssistantMessage } from "@/hooks/use-chat"
import type { SpeechStatus } from "@/hooks/use-speech"
import type { SourceNode } from "@/lib/api"
import { remarkCitations, stripCitations } from "@/lib/citations"

/** How long the Copy button shows that it worked. */
const COPIED_MS = 2000

export function UserMessageView({ text }: { text: string }) {
  return (
    <Message align="end">
      <MessageContent>
        <Bubble>
          <BubbleContent className="whitespace-pre-wrap">{text}</BubbleContent>
        </Bubble>
        <MessageFooter reveal="hover">
          <CopyButton text={text} />
        </MessageFooter>
      </MessageContent>
    </Message>
  )
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = React.useState(false)

  React.useEffect(() => {
    if (!copied) return
    const timer = window.setTimeout(() => setCopied(false), COPIED_MS)
    return () => window.clearTimeout(timer)
  }, [copied])

  const label = copied ? "Copied" : "Copy"
  return (
    <Button
      variant="ghost"
      size="icon-sm"
      aria-label={label}
      title={label}
      onClick={() => {
        navigator.clipboard
          .writeText(text)
          .then(() => setCopied(true))
          .catch(() => {
            // Clipboard refused (no permission): nothing useful to show.
          })
      }}
    >
      {copied ? <Check /> : <Copy />}
    </Button>
  )
}

function AnswerText({
  text,
  sources,
}: {
  text: string
  sources: Map<number, SourceNode>
}) {
  const validIds = React.useMemo(() => new Set(sources.keys()), [sources])
  const components = React.useMemo<Components>(
    () => ({
      cite: ({ node, children }) => {
        const ids = String(node?.properties.dataIds ?? "")
          .split(",")
          .map(Number)
        return <Citation ids={ids} sources={sources} fallback={children} />
      },
      pre: MarkdownCodeBlock,
    }),
    [sources]
  )

  return (
    <div className="prose prose-sm w-full max-w-none text-foreground md:prose-base dark:prose-invert prose-p:leading-relaxed">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath, [remarkCitations, { validIds }]]}
        rehypePlugins={[rehypeKatex]}
        components={components}
      >
        {text}
      </ReactMarkdown>
    </div>
  )
}

/**
 * One answer from Amy: "Thinking..." until the first words arrive, then the
 * text as it streams in, with its citations. Once complete: the sources it
 * cites and the Copy and Read aloud actions.
 */
export function AssistantMessageView({
  message,
  speech,
}: {
  message: AssistantMessage
  /** Present when text-to-speech is available. */
  speech?: {
    status: SpeechStatus
    error?: string
    onToggle: () => void
  }
}) {
  const { text, status, error } = message

  // Documents by number, for the citation previews.
  const sources = React.useMemo(
    () =>
      new Map(
        message.sources
          .filter((source) => source.id != null)
          .map((source) => [source.id!, source])
      ),
    [message.sources]
  )
  const cited = message.citedIds.flatMap((id) => sources.get(id) ?? [])

  const finished = status === "done" || (status === "stopped" && text !== "")

  return (
    <Message>
      <MessageContent>
        {/* Before the first words, Amy thinks right where the answer will
            appear. Then the text takes the full width: her live presence is
            the mascot at the top of the page. */}
        {status === "waiting" && (
          <div className="flex items-center gap-2">
            <AmyMascot state="thinking" className="size-8 shrink-0" />
            <Trace>
              <TraceLine status="running">
                <TraceTitle>Thinking...</TraceTitle>
              </TraceLine>
            </Trace>
          </div>
        )}
        {text !== "" && (
          <Bubble variant="ghost">
            <BubbleContent>
              <AnswerText text={text} sources={sources} />
            </BubbleContent>
          </Bubble>
        )}
        {/* Between chunks the text stands still: show that more is coming. */}
        {status === "streaming" && (
          <TypingIndicator label="Amy is still writing" />
        )}
        {status === "error" && (
          <Bubble variant="destructive">
            <BubbleContent>{error}</BubbleContent>
          </Bubble>
        )}
        {status === "stopped" && (
          <span className="text-xs text-muted-foreground">
            You stopped this answer.
          </span>
        )}
        {status === "done" && (
          <AnswerSources documents={cited} webSources={message.webSources} />
        )}
        {finished && (
          <MessageFooter className="gap-1">
            {/* The [n] markers mean nothing outside the chat: copy clean text. */}
            <CopyButton text={stripCitations(text)} />
            {speech && (
              <SpeakButton status={speech.status} onClick={speech.onToggle} />
            )}
            {speech?.error && (
              <span className="text-destructive">{speech.error}</span>
            )}
          </MessageFooter>
        )}
      </MessageContent>
    </Message>
  )
}
