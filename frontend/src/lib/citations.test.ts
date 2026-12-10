import { describe, expect, it } from "vitest"

import { remarkCitations, splitCitations, stripCitations } from "./citations"

const VALID = new Set([1, 2, 3])

describe("splitCitations", () => {
  it.each([
    ["Bans first [1].", ["Bans first ", { ids: [1] }, "."]],
    ["Bans [2][1].", ["Bans ", { ids: [2] }, { ids: [1] }, "."]],
    ["Bans [1, 3].", ["Bans ", { ids: [1, 3] }, "."]],
    ["[1] Bans.", [{ ids: [1] }, " Bans."]],
    ["Bans [1, 9].", ["Bans ", { ids: [1] }, "."]],
  ])("finds the citations in %j", (text, expected) => {
    expect(splitCitations(text, VALID)).toEqual(expected)
  })

  it.each([
    "The first pick is players[1].",
    "Bans first [9] and [0].",
    "Use slot [ 1 ] or [a] or [^1].",
    "An unfinished citation [1",
    "No citations here.",
  ])("leaves %j as plain text", (text) => {
    expect(splitCitations(text, VALID)).toEqual([text])
  })
})

describe("stripCitations", () => {
  it.each([
    ["Bans come first [1].", "Bans come first."],
    ["Bans first [1][3], then picks [2].", "Bans first, then picks."],
    ["Bans first [1, 3].", "Bans first."],
    ["Use `players[1]` early [2].", "Use `players[1]` early."],
    [
      "```python\nteam = [1]\n```\nThen rotate [3].",
      "```python\nteam = [1]\n```\nThen rotate.",
    ],
    ["```python\nteam = [1]", "```python\nteam = [1]"],
    ["See [1](https://example.com).", "See [1](https://example.com)."],
    [
      "Notes.\n\n[1]: https://example.com",
      "Notes.\n\n[1]: https://example.com",
    ],
    ["The first pick is players[1].", "The first pick is players[1]."],
  ])("strips %j", (text, expected) => {
    expect(stripCitations(text)).toBe(expected)
  })
})

describe("remarkCitations", () => {
  type Node = {
    type: string
    value?: string
    children?: Node[]
    data?: { hName?: string; hProperties?: Record<string, string> }
  }

  function run(tree: Node): Node {
    remarkCitations({ validIds: VALID })(tree)
    return tree
  }

  it("turns citations in text into cite elements", () => {
    const tree = run({
      type: "root",
      children: [
        { type: "paragraph", children: [{ type: "text", value: "Bans [1]." }] },
      ],
    })
    const [before, cite, after] = tree.children![0].children!
    expect(before).toEqual({ type: "text", value: "Bans " })
    expect(cite.data).toEqual({
      hName: "cite",
      hProperties: { dataIds: "1" },
    })
    expect(after).toEqual({ type: "text", value: "." })
  })

  it("leaves inline code and links alone", () => {
    const code = { type: "inlineCode", value: "players[1]" }
    const link = {
      type: "link",
      children: [{ type: "text", value: "[1]" }],
    }
    const tree = run({ type: "paragraph", children: [code, link] })
    expect(tree.children).toEqual([code, link])
  })
})
