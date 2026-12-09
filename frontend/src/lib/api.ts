import { createSseParser } from "@/lib/sse"

export interface QueryRequest {
  question: string
  top_k?: number
  enable_google_search?: boolean
}

export interface SourceNode {
  source_type: "document" | "web"
  /** The number the answer uses to cite this document, as [n] (documents only). */
  id?: number | null
  text: string
  file_name?: string
  url?: string
  title?: string
  score?: number
  metadata?: Record<string, unknown>
}

export interface QueryResponse {
  answer: string
  sources: SourceNode[]
  llm_model: string
  query_time_ms: number
}

export interface HealthResponse {
  status: string
  google_search_enabled: boolean
  tts_enabled: boolean
}

/** The last event of an answer that completed. */
export interface StreamDone {
  cited_ids: number[]
  web_sources: SourceNode[]
  llm_model: string | null
  query_time_ms: number
}

export interface StreamHandlers {
  /** First: the numbered documents the answer can cite. */
  onSources: (sources: SourceNode[]) => void
  /** A piece of the answer, to append to the text received so far. */
  onDelta: (text: string) => void
  /** Last, when the answer is complete. */
  onDone: (done: StreamDone) => void
  /** Last, when the answer stops halfway: the text so far is incomplete. */
  onError: (detail: string) => void
}

// Relative URLs by default: in production FastAPI serves the app and the API on the
// same origin, and in development the Vite proxy forwards these routes.
const API_BASE_URL = import.meta.env.VITE_API_URL || ""

// Throw an Error with the backend's message if the request failed.
async function ensureOk(response: Response, fallback: string): Promise<void> {
  if (response.ok) return
  let detail = fallback
  try {
    const data = await response.json()
    // Our own errors send a string; Pydantic validation errors send a list.
    if (typeof data.detail === "string") detail = data.detail
  } catch {
    // The body was not JSON: keep the fallback message.
  }
  throw new Error(detail)
}

export async function askQuestion(
  request: QueryRequest
): Promise<QueryResponse> {
  const response = await fetch(`${API_BASE_URL}/query`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(request),
  })

  await ensureOk(response, "Failed to get an answer from the backend.")

  return await response.json()
}

const CUT_OFF_DETAIL = "The answer was cut off. Please try again."

/**
 * Ask a question and receive the answer as it is written (server-sent events).
 *
 * Rejects, before any handler runs, if the backend refuses the question (for
 * example busy or rate-limited). After that, every outcome goes through the
 * handlers: `onDone` or `onError` is always the last call. Aborting the signal
 * rejects with an AbortError and calls no further handler.
 */
export async function streamQuestion(
  request: QueryRequest,
  handlers: StreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/query/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(request),
    signal,
  })

  await ensureOk(response, "Failed to get an answer from the backend.")
  if (!response.body)
    throw new Error("Failed to get an answer from the backend.")

  let finished = false
  const parser = createSseParser(({ event, data }) => {
    if (finished) return
    const payload = JSON.parse(data)
    switch (event) {
      case "sources":
        handlers.onSources(payload.sources)
        break
      case "delta":
        handlers.onDelta(payload.text)
        break
      case "done":
        finished = true
        handlers.onDone(payload)
        break
      case "error":
        finished = true
        handlers.onError(payload.detail)
        break
    }
  })

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      parser.push(value)
      if (finished) break
    }
    parser.flush()
  } catch (err) {
    // Aborted on purpose: let the caller see it, without reporting an error.
    if (signal?.aborted) throw err
    // The connection dropped halfway: report it like a failed answer.
  } finally {
    reader.cancel().catch(() => {})
  }

  signal?.throwIfAborted()
  if (!finished) handlers.onError(CUT_OFF_DETAIL)
}

export async function getHealth(): Promise<HealthResponse> {
  const response = await fetch(`${API_BASE_URL}/health`, {
    method: "GET",
  })

  await ensureOk(response, "Failed to get health status from the backend.")

  return await response.json()
}

export async function synthesizeSpeech(
  text: string,
  signal?: AbortSignal
): Promise<Blob> {
  const response = await fetch(`${API_BASE_URL}/tts`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ text }),
    signal,
  })

  await ensureOk(response, "Failed to synthesize speech from the backend.")

  return await response.blob()
}
