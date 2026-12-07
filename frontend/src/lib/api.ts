export interface QueryRequest {
  question: string
  top_k?: number
  enable_google_search?: boolean
}

export interface SourceNode {
  source_type: "document" | "web"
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
  tts_enabled: boolean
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
