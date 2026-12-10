/**
 * A Server-Sent Events parser for a stream read piece by piece.
 *
 * The network can split an event anywhere, even in the middle of a line, so
 * text is buffered until a blank line ends the event.
 */

export type SseEvent = { event: string; data: string }

export function createSseParser(onEvent: (event: SseEvent) => void) {
  let buffer = ""
  let eventName = ""
  let dataLines: string[] = []

  function dispatch() {
    if (dataLines.length > 0) {
      onEvent({ event: eventName || "message", data: dataLines.join("\n") })
    }
    eventName = ""
    dataLines = []
  }

  function readLine(line: string) {
    if (line === "") {
      dispatch()
      return
    }
    if (line.startsWith(":")) return // a comment, e.g. a keep-alive

    const colon = line.indexOf(":")
    const field = colon === -1 ? line : line.slice(0, colon)
    let value = colon === -1 ? "" : line.slice(colon + 1)
    if (value.startsWith(" ")) value = value.slice(1)

    if (field === "event") eventName = value
    else if (field === "data") dataLines.push(value)
  }

  return {
    /** Add the next piece of text received from the network. */
    push(chunk: string) {
      buffer += chunk
      // A "\r" at the very end may be the first half of a "\r\n": wait for the next piece.
      const held = buffer.endsWith("\r") ? "\r" : ""
      const lines = buffer
        .slice(0, buffer.length - held.length)
        .split(/\r\n|\r|\n/)
      // The last piece may be an incomplete line: keep it for the next push.
      buffer = (lines.pop() ?? "") + held
      for (const line of lines) readLine(line)
    },
    /** The stream is over: deliver an event the server did not end with a blank line. */
    flush() {
      if (buffer) readLine(buffer)
      buffer = ""
      dispatch()
    },
  }
}
