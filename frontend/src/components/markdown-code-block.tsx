import * as React from "react"

import {
  CodeBlock,
  CodeBlockActions,
  CodeBlockContent,
  CodeBlockCopyButton,
  CodeBlockHeader,
  CodeBlockLine,
  CodeBlockTitle,
} from "@/components/ui/code-block"
import { useHighlightedCode } from "@/hooks/use-highlighted-code"

/**
 * A fenced code block from a Markdown answer, for react-markdown's `pre`: the
 * language on top, a Copy button and syntax colors. Inline code is a bare
 * `code` and keeps the text's own style.
 */
export function MarkdownCodeBlock({ children }: React.ComponentProps<"pre">) {
  // react-markdown renders a fence as <pre><code class="language-x">text</code></pre>.
  const code = React.isValidElement<React.ComponentProps<"code">>(children)
    ? children.props
    : undefined
  const text = typeof code?.children === "string" ? code.children : ""
  const language = /language-(\S+)/.exec(code?.className ?? "")?.[1] ?? ""
  const lines = useHighlightedCode(text, language)

  return (
    <CodeBlock className="not-prose my-4">
      <CodeBlockHeader>
        <CodeBlockTitle>{language || "text"}</CodeBlockTitle>
        <CodeBlockActions>
          <CodeBlockCopyButton value={text.replace(/\n$/, "")} />
        </CodeBlockActions>
      </CodeBlockHeader>
      <CodeBlockContent>
        {lines.map((line, index) => (
          <CodeBlockLine key={index}>{line}</CodeBlockLine>
        ))}
      </CodeBlockContent>
    </CodeBlock>
  )
}
