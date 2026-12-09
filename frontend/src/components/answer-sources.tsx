import { FileText, Globe, LibraryBig } from "lucide-react"

import {
  Trace,
  TraceCollapsible,
  TraceCollapsibleContent,
  TraceCollapsibleTrigger,
  TraceIcon,
  TraceLine,
  TraceTitle,
} from "@/components/ui/trace"
import type { SourceNode } from "@/lib/api"

/**
 * The sources of a finished answer, folded under "Sources (n)": the documents
 * it cites, by number, then the web pages it used.
 */
export function AnswerSources({
  documents,
  webSources,
}: {
  documents: SourceNode[]
  webSources: SourceNode[]
}) {
  const count = documents.length + webSources.length
  if (count === 0) return null

  return (
    <Trace>
      <TraceCollapsible>
        <TraceCollapsibleTrigger>
          <TraceLine>
            <TraceIcon>
              <LibraryBig />
            </TraceIcon>
            <TraceTitle>Sources ({count})</TraceTitle>
          </TraceLine>
        </TraceCollapsibleTrigger>
        <TraceCollapsibleContent>
          <ul className="flex flex-col gap-1.5">
            {documents.map((source) => (
              <li key={`doc-${source.id}`}>
                <TraceLine>
                  <TraceIcon>
                    <FileText />
                  </TraceIcon>
                  <TraceTitle>
                    [{source.id}] {source.file_name ?? source.title}
                  </TraceTitle>
                </TraceLine>
              </li>
            ))}
            {webSources.map((source) => (
              <li key={`web-${source.url}`}>
                <a href={source.url} target="_blank" rel="noreferrer">
                  <TraceLine>
                    <TraceIcon>
                      <Globe />
                    </TraceIcon>
                    <TraceTitle>{source.title || source.url}</TraceTitle>
                  </TraceLine>
                </a>
              </li>
            ))}
          </ul>
        </TraceCollapsibleContent>
      </TraceCollapsible>
    </Trace>
  )
}
