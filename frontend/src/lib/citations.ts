/**
 * Inline citations: the answer cites its documents as [1] or [1, 3].
 *
 * The rules match the backend (backend/app/citations.py): an index glued to a
 * word (players[1]), a Markdown link ([1](https://...)), a reference definition
 * ("[1]: https://...") and anything inside code are never citations.
 */

// A citation inside plain text. Not glued to a word, not followed by "(".
const CITATION = /(?<!\w)\[(\d+(?:[ \t]*,[ \t]*\d+)*)\](?!\()/g

export type CitationPart = string | { ids: number[] }

/**
 * Split plain text into text and citations. Only numbers in `validIds` count:
 * a citation with none of them (a "[9]" with 3 sources) stays plain text.
 */
export function splitCitations(
  text: string,
  validIds: ReadonlySet<number>
): CitationPart[] {
  const parts: CitationPart[] = []
  let last = 0
  for (const match of text.matchAll(CITATION)) {
    const ids = match[1]
      .split(",")
      .map((n) => Number(n.trim()))
      .filter((id) => validIds.has(id))
    if (ids.length === 0) continue
    if (match.index > last) parts.push(text.slice(last, match.index))
    parts.push({ ids: [...new Set(ids)] })
    last = match.index + match[0].length
  }
  if (last < text.length) parts.push(text.slice(last))
  return parts
}

// For whole Markdown, where code and reference definitions must be skipped.
const SKIP = String.raw`\x60\x60\x60[\s\S]*?(?:\x60\x60\x60|(?![\s\S]))|\x60[^\x60\n]*\x60|^[ \t]*\[\d+\]:[^\n]*$`
const STRIPPABLE = new RegExp(
  String.raw`(${SKIP})|[ \t]*(?<!\w)\[\d+(?:[ \t]*,[ \t]*\d+)*\](?!\()`,
  "gm"
)

/** Remove the citations from an answer, e.g. before copying it. Code is left as is. */
export function stripCitations(markdown: string): string {
  return markdown.replace(STRIPPABLE, (_match, skip?: string) => skip ?? "")
}

// ---- remark plugin ----

// The few Markdown tree fields this plugin reads or writes.
type MdNode = {
  type: string
  value?: string
  children?: MdNode[]
  data?: { hName?: string; hProperties?: Record<string, string> }
}

/**
 * A remark plugin that turns citations in plain text into <cite data-ids="1,3">
 * elements, for the Markdown renderer to show as chips. Code, inline code and
 * links are separate nodes, so their text is never touched.
 */
export function remarkCitations(options: { validIds: ReadonlySet<number> }) {
  return (tree: MdNode) => transform(tree, options.validIds)
}

function transform(node: MdNode, validIds: ReadonlySet<number>) {
  if (!node.children || node.type === "link" || node.type === "linkReference") {
    return
  }
  node.children = node.children.flatMap((child) => {
    if (child.type !== "text" || child.value === undefined) {
      transform(child, validIds)
      return [child]
    }
    return splitCitations(child.value, validIds).map((part) =>
      typeof part === "string"
        ? { type: "text", value: part }
        : {
            type: "citation",
            data: {
              hName: "cite",
              hProperties: { dataIds: part.ids.join(",") },
            },
            children: [{ type: "text", value: `[${part.ids.join(", ")}]` }],
          }
    )
  })
}
