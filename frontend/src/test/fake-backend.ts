import { vi } from "vitest"

/** One server-sent event, as the backend writes it. */
export function sse(event: string, data: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`
}

/**
 * The answer the backend is streaming for one request. The test writes it
 * piece by piece, so it can look at the app in between.
 */
export type FakeStream = {
  /** The JSON body the app sent. */
  request: Record<string, unknown>
  write: (text: string) => void
  /** The server ends the response. */
  close: () => void
  /** The connection drops. */
  drop: () => void
  /** The app stopped reading the response (it cancelled the stream). */
  readonly cancelled: boolean
}

/**
 * Replaces `fetch` with a fake backend. Each request gets the next reply:
 * `"stream"` opens a stream the test writes to, a number answers with that
 * HTTP status and `body`. Aborting a request behaves like the real fetch:
 * it rejects before the response, and errors the stream after it.
 */
export function fakeBackend(
  ...replies: ("stream" | { status: number; body: string })[]
) {
  const streams: FakeStream[] = []
  const requests: Record<string, unknown>[] = []

  const fetch = vi.fn(async (_url: string, init: RequestInit) => {
    const request = JSON.parse(String(init.body))
    requests.push(request)
    const signal = init.signal ?? undefined
    signal?.throwIfAborted()

    const reply = replies.shift() ?? "stream"
    if (reply !== "stream") {
      return new Response(reply.body, { status: reply.status })
    }

    const encoder = new TextEncoder()
    let controller!: ReadableStreamDefaultController<Uint8Array>
    let cancelled = false
    let open = true
    const body = new ReadableStream<Uint8Array>({
      start: (c) => {
        controller = c
      },
      cancel: () => {
        cancelled = true
        open = false
      },
    })
    signal?.addEventListener("abort", () => {
      if (open) controller.error(signal.reason)
      open = false
    })
    streams.push({
      request,
      write: (text) => {
        if (open) controller.enqueue(encoder.encode(text))
      },
      close: () => {
        if (open) controller.close()
        open = false
      },
      drop: () => {
        if (open) controller.error(new TypeError("network error"))
        open = false
      },
      get cancelled() {
        return cancelled
      },
    })
    return new Response(body, {
      status: 200,
      headers: { "Content-Type": "text/event-stream" },
    })
  })

  vi.stubGlobal("fetch", fetch)
  return { fetch, streams, requests }
}
