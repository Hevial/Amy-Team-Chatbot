import * as React from "react"

import { cn } from "@/lib/utils"

/** Seconds between one dot and the next, so they rise in a wave. */
const DOT_STAGGER = 0.16

/**
 * Three dots that rise in turn: more is on its way. The label is for screen
 * readers only.
 */
function TypingIndicator({
  className,
  label = "Writing...",
  ...props
}: React.ComponentProps<"span"> & { label?: string }) {
  return (
    <span
      data-slot="typing-indicator"
      role="status"
      className={cn(
        "inline-flex h-5 items-center gap-1 text-muted-foreground",
        className
      )}
      {...props}
    >
      {[0, 1, 2].map((index) => (
        <span
          key={index}
          aria-hidden
          className="size-1.5 animate-typing-dot rounded-full bg-current motion-reduce:animate-none"
          style={{ animationDelay: `${index * DOT_STAGGER}s` }}
        />
      ))}
      <span className="sr-only">{label}</span>
    </span>
  )
}

export { TypingIndicator }
