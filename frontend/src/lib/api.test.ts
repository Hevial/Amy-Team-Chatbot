import { afterEach, describe, expect, it, vi } from "vitest"

import { fakeBackend, sse } from "@/test/fake-backend"

import { streamQuestion, type StreamHandlers } from "./api"

const SOURCE = { source_type: "document", id: 1, text: "Draft notes" }
const DONE = {
  cited_ids: [1],
  web_sources: [],
  llm_model: "test-model",
  query_time_ms: 5,
}

/** Records every handler call, in order. */
function recorder() {
  const calls: [string, unknown][] = []
  const handlers: StreamHandlers = {
    onSources: (sources) => calls.push(["sources", sources]),
    onDelta: (text) => calls.push(["delta", text]),
    onDone: (done) => calls.push(["done", done]),
    onError: (detail) => calls.push(["error", detail]),
  }
  return { calls, handlers }
}

/** Ask, and wait until the backend has opened the stream. */
async function ask(signal?: AbortSignal) {
  const backend = fakeBackend("stream")
  const { calls, handlers } = recorder()
  const answer = streamQuestion({ question: "Why?" }, handlers, signal)
  await vi.waitFor(() => expect(backend.streams).toHaveLength(1))
  return { answer, calls, stream: backend.streams[0] }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe("streamQuestion", () => {
  it("passes the sources, the text and the end on, in order", async () => {
    const { answer, calls, stream } = await ask()
    stream.write(sse("sources", { sources: [SOURCE] }))
    stream.write(sse("delta", { text: "Bans " }))
    stream.write(sse("delta", { text: "first [1]." }))
    stream.write(sse("done", DONE))
    stream.close()
    await answer

    expect(calls).toEqual([
      ["sources", [SOURCE]],
      ["delta", "Bans "],
      ["delta", "first [1]."],
      ["done", DONE],
    ])
  })

  it("stops reading once the answer is done", async () => {
    const { answer, calls, stream } = await ask()
    stream.write(sse("done", DONE) + sse("delta", { text: "late" }))
    // The server never closes: the answer must not wait for it.
    await answer

    expect(calls).toEqual([["done", DONE]])
    // The cancel reaches the response a moment later, through the decoder.
    await vi.waitFor(() => expect(stream.cancelled).toBe(true))
  })

  it("reports an error the backend sends halfway, keeping what came before", async () => {
    const { answer, calls, stream } = await ask()
    stream.write(sse("delta", { text: "Half" }))
    stream.write(sse("error", { detail: "Gemini is busy." }))
    stream.write(sse("delta", { text: "late" }))
    await answer

    expect(calls).toEqual([
      ["delta", "Half"],
      ["error", "Gemini is busy."],
    ])
  })

  it("reports an answer cut off when the server closes without an end", async () => {
    const { answer, calls, stream } = await ask()
    stream.write(sse("delta", { text: "Half" }))
    stream.close()
    await answer

    expect(calls).toEqual([
      ["delta", "Half"],
      ["error", "The answer was cut off. Please try again."],
    ])
  })

  it("reports an answer cut off when the connection drops", async () => {
    const { answer, calls, stream } = await ask()
    stream.write(sse("delta", { text: "Half" }))
    // A drop discards whatever has not been read yet: let the text arrive first.
    await vi.waitFor(() => expect(calls).toHaveLength(1))
    stream.drop()
    await answer

    expect(calls).toEqual([
      ["delta", "Half"],
      ["error", "The answer was cut off. Please try again."],
    ])
  })

  it("reports an answer cut off when an event is not valid JSON", async () => {
    const { answer, calls, stream } = await ask()
    stream.write("event: delta\ndata: {not json\n\n")
    await answer

    expect(calls).toEqual([
      ["error", "The answer was cut off. Please try again."],
    ])
  })

  it("rejects with an AbortError and no handler call when stopped halfway", async () => {
    const controller = new AbortController()
    const { answer, calls, stream } = await ask(controller.signal)
    stream.write(sse("delta", { text: "Half" }))
    await vi.waitFor(() => expect(calls).toHaveLength(1))
    controller.abort()

    await expect(answer).rejects.toMatchObject({ name: "AbortError" })
    expect(calls).toEqual([["delta", "Half"]])
  })

  it("rejects with an AbortError when stopped before the response", async () => {
    fakeBackend("stream")
    const { calls, handlers } = recorder()
    const controller = new AbortController()
    controller.abort()

    await expect(
      streamQuestion({ question: "Why?" }, handlers, controller.signal)
    ).rejects.toMatchObject({ name: "AbortError" })
    expect(calls).toEqual([])
  })

  it.each([
    [
      "the backend's own message",
      { status: 503, body: JSON.stringify({ detail: "Gemini is busy." }) },
      "Gemini is busy.",
    ],
    [
      "a generic message for a validation error",
      { status: 422, body: JSON.stringify({ detail: [{ msg: "too long" }] }) },
      "Failed to get an answer from the backend.",
    ],
    [
      "a generic message for a body that is not JSON",
      { status: 502, body: "<html>Bad Gateway</html>" },
      "Failed to get an answer from the backend.",
    ],
  ])(
    "rejects a refused question with %s, before any handler",
    async (_, reply, message) => {
      fakeBackend(reply)
      const { calls, handlers } = recorder()

      await expect(
        streamQuestion({ question: "Why?" }, handlers)
      ).rejects.toThrow(message)
      expect(calls).toEqual([])
    }
  )
})
