import * as React from "react"

import { streamQuestion, type Exchange, type SourceNode } from "@/lib/api"

/** Deep Search reads more documents before answering. */
const DEEP_SEARCH_TOP_K = 15

/** How much of the conversation goes with each question (the backend's limit). */
const MAX_HISTORY_EXCHANGES = 5

export type UserMessage = {
  id: string
  role: "user"
  text: string
}

/**
 * - waiting: asked, no text yet
 * - streaming: the text is arriving
 * - done: complete
 * - stopped: the user stopped it (the text so far stays)
 * - error: the answer failed (`error` says why; any text so far stays)
 */
export type AnswerStatus =
  "waiting" | "streaming" | "done" | "stopped" | "error"

export type AssistantMessage = {
  id: string
  role: "assistant"
  text: string
  status: AnswerStatus
  /** The numbered documents the answer can cite, as [n]. */
  sources: SourceNode[]
  /** The documents the answer actually cites (known once it is done). */
  citedIds: number[]
  webSources: SourceNode[]
  error?: string
}

export type ChatMessage = UserMessage | AssistantMessage

export type SendOptions = {
  deepSearch: boolean
  webSearch: boolean
}

let lastId = 0
function newId() {
  lastId += 1
  return String(lastId)
}

/**
 * The latest questions with their answers, oldest first. An answer that failed,
 * or that was stopped before any text, is left out together with its question.
 */
export function recentExchanges(messages: ChatMessage[]): Exchange[] {
  const exchanges: Exchange[] = []
  let question = ""
  for (const message of messages) {
    if (message.role === "user") {
      question = message.text
    } else if (
      (message.status === "done" || message.status === "stopped") &&
      message.text.trim()
    ) {
      exchanges.push({ question, answer: message.text })
    }
  }
  return exchanges.slice(-MAX_HISTORY_EXCHANGES)
}

/**
 * The conversation: asks one question at a time and streams each answer into
 * its message.
 */
export function useChat() {
  const [messages, setMessages] = React.useState<ChatMessage[]>([])
  const [isBusy, setIsBusy] = React.useState(false)
  const controllerRef = React.useRef<AbortController | null>(null)

  const send = React.useCallback(
    async (question: string, { deepSearch, webSearch }: SendOptions) => {
      const text = question.trim()
      // One answer at a time: the user can stop the current one first.
      if (!text || controllerRef.current) return

      const controller = new AbortController()
      controllerRef.current = controller
      setIsBusy(true)

      const answerId = newId()
      setMessages((previous) => [
        ...previous,
        { id: newId(), role: "user", text },
        {
          id: answerId,
          role: "assistant",
          text: "",
          status: "waiting",
          sources: [],
          citedIds: [],
          webSources: [],
        },
      ])

      const update = (
        change: (message: AssistantMessage) => Partial<AssistantMessage>
      ) =>
        setMessages((previous) =>
          previous.map((message) =>
            message.id === answerId && message.role === "assistant"
              ? { ...message, ...change(message) }
              : message
          )
        )

      try {
        await streamQuestion(
          {
            question: text,
            top_k: deepSearch ? DEEP_SEARCH_TOP_K : undefined,
            enable_google_search: webSearch,
            // `messages` is still the conversation before this question.
            history: recentExchanges(messages),
          },
          {
            onSources: (sources) => update(() => ({ sources })),
            onDelta: (delta) =>
              update((message) => ({
                text: message.text + delta,
                status: "streaming",
              })),
            onDone: (done) =>
              update(() => ({
                status: "done",
                citedIds: done.cited_ids,
                webSources: done.web_sources,
              })),
            onError: (detail) =>
              update(() => ({ status: "error", error: detail })),
          },
          controller.signal
        )
      } catch (err) {
        if (controller.signal.aborted) {
          update(() => ({ status: "stopped" }))
        } else {
          const detail =
            err instanceof Error && err.message
              ? err.message
              : "Failed to get an answer from the backend."
          update(() => ({ status: "error", error: detail }))
        }
      } finally {
        // reset() may already have moved on to a new conversation.
        if (controllerRef.current === controller) {
          controllerRef.current = null
          setIsBusy(false)
        }
      }
    },
    [messages]
  )

  /** Stop the answer being written; the text so far stays. */
  const stop = React.useCallback(() => {
    controllerRef.current?.abort()
  }, [])

  /** Start a new conversation. */
  const reset = React.useCallback(() => {
    controllerRef.current?.abort()
    controllerRef.current = null
    setIsBusy(false)
    setMessages([])
  }, [])

  // Stop the answer if the page using the hook goes away.
  React.useEffect(() => () => controllerRef.current?.abort(), [])

  return { messages, isBusy, send, stop, reset }
}
