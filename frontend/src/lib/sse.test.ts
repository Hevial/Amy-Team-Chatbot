import { describe, expect, it } from "vitest"

import { createSseParser, type SseEvent } from "./sse"

function parse(chunks: string[], flush = true): SseEvent[] {
  const events: SseEvent[] = []
  const parser = createSseParser((event) => events.push(event))
  for (const chunk of chunks) parser.push(chunk)
  if (flush) parser.flush()
  return events
}

describe("createSseParser", () => {
  it("reads named events", () => {
    expect(
      parse(['event: delta\ndata: {"text":"Hi"}\n\nevent: done\ndata: {}\n\n'])
    ).toEqual([
      { event: "delta", data: '{"text":"Hi"}' },
      { event: "done", data: "{}" },
    ])
  })

  it.each([
    ["LF", "\n"],
    ["CRLF", "\r\n"],
  ])("joins an event split anywhere by the network (%s)", (_, eol) => {
    const whole = `event: delta${eol}data: {"text":"Bans first"}${eol}${eol}`
    for (let cut = 1; cut < whole.length; cut++) {
      expect(parse([whole.slice(0, cut), whole.slice(cut)])).toEqual([
        { event: "delta", data: '{"text":"Bans first"}' },
      ])
    }
  })

  it("waits for the blank line before delivering an event", () => {
    expect(parse(["event: delta\ndata: {}\n"], false)).toEqual([])
  })

  it("delivers a last event that was not ended by a blank line", () => {
    expect(parse(["event: done\ndata: {}"])).toEqual([
      { event: "done", data: "{}" },
    ])
  })

  it("accepts CRLF line endings", () => {
    expect(parse(["event: delta\r\ndata: x\r\n\r\n"])).toEqual([
      { event: "delta", data: "x" },
    ])
  })

  it("joins multi-line data and defaults the event name", () => {
    expect(parse(["data: a\ndata: b\n\n"])).toEqual([
      { event: "message", data: "a\nb" },
    ])
  })

  it("ignores comments and lines without data", () => {
    expect(parse([": keep-alive\n\nevent: ping\n\n"])).toEqual([])
  })
})
