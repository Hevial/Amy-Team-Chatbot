// @vitest-environment jsdom
import { act, renderHook, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { fakeBackend, sse } from "@/test/fake-backend"

import { useChat, type AssistantMessage, type SendOptions } from "./use-chat"

const OPTIONS: SendOptions = { deepSearch: false, webSearch: false }
const DONE = {
  cited_ids: [1],
  web_sources: [],
  llm_model: "test-model",
  query_time_ms: 5,
}

function lastAnswer(messages: ReturnType<typeof useChat>["messages"]) {
  return messages.at(-1) as AssistantMessage
}

/** Render the chat and ask one question, without waiting for the answer. */
async function startChat(...replies: Parameters<typeof fakeBackend>) {
  const backend = fakeBackend(...replies)
  const chat = renderHook(() => useChat())
  let sent!: Promise<void>
  act(() => {
    sent = chat.result.current.send("  Why bans first?  ", OPTIONS)
  })
  return { backend, chat, sent }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe("useChat", () => {
  it("streams an answer into its message, from waiting to done", async () => {
    const { backend, chat, sent } = await startChat("stream")
    const current = () => chat.result.current

    expect(current().isBusy).toBe(true)
    expect(current().messages).toMatchObject([
      { role: "user", text: "Why bans first?" },
      { role: "assistant", text: "", status: "waiting" },
    ])

    await waitFor(() => expect(backend.streams).toHaveLength(1))
    const stream = backend.streams[0]
    stream.write(
      sse("sources", {
        sources: [{ source_type: "document", id: 1, text: "Notes" }],
      })
    )
    stream.write(sse("delta", { text: "Bans " }))
    await waitFor(() =>
      expect(lastAnswer(current().messages)).toMatchObject({
        text: "Bans ",
        status: "streaming",
      })
    )

    stream.write(sse("delta", { text: "first [1]." }))
    stream.write(sse("done", DONE))
    await act(() => sent)

    expect(lastAnswer(current().messages)).toMatchObject({
      text: "Bans first [1].",
      status: "done",
      citedIds: [1],
      sources: [{ id: 1 }],
    })
    expect(current().isBusy).toBe(false)
  })

  it("sends Deep Search and Web Search with the question", async () => {
    const backend = fakeBackend("stream")
    const chat = renderHook(() => useChat())
    act(() => {
      void chat.result.current.send("Why?", {
        deepSearch: true,
        webSearch: true,
      })
    })

    await waitFor(() => expect(backend.requests).toHaveLength(1))
    expect(backend.requests[0]).toEqual({
      question: "Why?",
      top_k: 15,
      enable_google_search: true,
    })
    act(() => chat.result.current.stop())
  })

  it("ignores an empty question", async () => {
    const backend = fakeBackend()
    const chat = renderHook(() => useChat())
    await act(() => chat.result.current.send("   \n ", OPTIONS))

    expect(chat.result.current.messages).toEqual([])
    expect(chat.result.current.isBusy).toBe(false)
    expect(backend.fetch).not.toHaveBeenCalled()
  })

  it("asks one question at a time", async () => {
    const { backend, chat } = await startChat("stream")
    await act(() => chat.result.current.send("Another?", OPTIONS))

    expect(chat.result.current.messages).toHaveLength(2)
    expect(backend.fetch).toHaveBeenCalledTimes(1)
    act(() => chat.result.current.stop())
  })

  it("keeps the text so far when stopped halfway", async () => {
    const { backend, chat, sent } = await startChat("stream")
    await waitFor(() => expect(backend.streams).toHaveLength(1))
    backend.streams[0].write(sse("delta", { text: "Half" }))
    await waitFor(() =>
      expect(lastAnswer(chat.result.current.messages).text).toBe("Half")
    )

    act(() => chat.result.current.stop())
    await act(() => sent)

    expect(lastAnswer(chat.result.current.messages)).toMatchObject({
      text: "Half",
      status: "stopped",
    })
    expect(chat.result.current.isBusy).toBe(false)
  })

  it("can be stopped before the first words", async () => {
    const { backend, chat, sent } = await startChat("stream")
    await waitFor(() => expect(backend.streams).toHaveLength(1))

    act(() => chat.result.current.stop())
    await act(() => sent)

    expect(lastAnswer(chat.result.current.messages)).toMatchObject({
      text: "",
      status: "stopped",
    })
    expect(chat.result.current.isBusy).toBe(false)
  })

  it("shows why the backend refused the question", async () => {
    const { chat, sent } = await startChat({
      status: 503,
      body: JSON.stringify({ detail: "Gemini is busy." }),
    })
    await act(() => sent)

    expect(lastAnswer(chat.result.current.messages)).toMatchObject({
      status: "error",
      error: "Gemini is busy.",
    })
    expect(chat.result.current.isBusy).toBe(false)
  })

  it("keeps the text so far when the answer fails halfway", async () => {
    const { backend, chat, sent } = await startChat("stream")
    await waitFor(() => expect(backend.streams).toHaveLength(1))
    backend.streams[0].write(sse("delta", { text: "Half" }))
    backend.streams[0].close()
    await act(() => sent)

    expect(lastAnswer(chat.result.current.messages)).toMatchObject({
      text: "Half",
      status: "error",
      error: "The answer was cut off. Please try again.",
    })
  })

  it("starts over cleanly while an answer is being written", async () => {
    const { backend, chat, sent } = await startChat("stream", "stream")
    await waitFor(() => expect(backend.streams).toHaveLength(1))
    backend.streams[0].write(sse("delta", { text: "Old" }))

    act(() => chat.result.current.reset())
    expect(chat.result.current.messages).toEqual([])
    expect(chat.result.current.isBusy).toBe(false)

    // A new question right away: the old answer must not leak into it.
    let next!: Promise<void>
    act(() => {
      next = chat.result.current.send("New question", OPTIONS)
    })
    await act(() => sent)
    // The old answer winding down must not free the chat for a second question.
    expect(chat.result.current.isBusy).toBe(true)
    await waitFor(() => expect(backend.streams).toHaveLength(2))
    backend.streams[1].write(sse("delta", { text: "New" }))
    backend.streams[1].write(sse("done", DONE))
    await act(() => next)

    expect(chat.result.current.messages).toMatchObject([
      { role: "user", text: "New question" },
      { role: "assistant", text: "New", status: "done" },
    ])
    expect(chat.result.current.isBusy).toBe(false)
  })

  it("stops the answer when the chat goes away", async () => {
    const { backend, chat, sent } = await startChat("stream")
    await waitFor(() => expect(backend.streams).toHaveLength(1))

    chat.unmount()
    await sent

    await waitFor(() =>
      expect(backend.fetch.mock.calls[0][1].signal?.aborted).toBe(true)
    )
  })
})
