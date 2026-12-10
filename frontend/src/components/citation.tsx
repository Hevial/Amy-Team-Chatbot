import type { ReactNode } from "react"
import { FileText } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import {
  HoverCard,
  HoverCardContent,
  HoverCardTrigger,
} from "@/components/ui/hover-card"
import type { SourceNode } from "@/lib/api"

/** How much of the excerpt the preview shows. */
const EXCERPT_CHARS = 280

function excerpt(text: string) {
  const flat = text.replace(/\s+/g, " ").trim()
  return flat.length > EXCERPT_CHARS
    ? `${flat.slice(0, EXCERPT_CHARS).trimEnd()}...`
    : flat
}

/** One cited document: its number, with a preview of the document on hover. */
function CitationChip({ id, source }: { id: number; source: SourceNode }) {
  const name = source.file_name ?? source.title ?? `Document ${id}`
  return (
    <HoverCard>
      <HoverCardTrigger
        render={
          <Badge
            variant="secondary"
            render={<button type="button" />}
            aria-label={`Source ${id}: ${name}`}
          />
        }
      >
        {id}
      </HoverCardTrigger>
      <HoverCardContent side="top" className="flex flex-col gap-2">
        <span className="flex min-w-0 items-center gap-2 font-medium">
          <FileText className="size-4 shrink-0 text-muted-foreground" />
          <span className="truncate">{name}</span>
        </span>
        <span className="text-muted-foreground">{excerpt(source.text)}</span>
      </HoverCardContent>
    </HoverCard>
  )
}

/**
 * A citation in the answer, as `<cite data-ids="1,3">` from remarkCitations:
 * one chip per document. An id without a known document stays plain text.
 */
export function Citation({
  ids,
  sources,
  fallback,
}: {
  ids: number[]
  sources: Map<number, SourceNode>
  fallback: ReactNode
}) {
  const known = ids.filter((id) => sources.has(id))
  if (known.length === 0) return <>{fallback}</>
  return (
    <span className="mx-0.5 inline-flex gap-0.5 align-text-top">
      {known.map((id) => (
        <CitationChip key={id} id={id} source={sources.get(id)!} />
      ))}
    </span>
  )
}
