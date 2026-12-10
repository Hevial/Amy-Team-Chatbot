import * as React from "react"

import { useOrbPaint, type OrbPaint } from "@/hooks/use-orb-paint"
import { cn } from "@/lib/utils"

export type MascotState = "idle" | "thinking" | "talking"

// The mascot's own palette: it is an illustration, so it keeps the same colors
// in light and dark mode. The animations live in index.css (.amy-mascot).
const FACE = "#2a1145"
const GEAR = "#c4b5fd"
const LIGHT = "#ddd6fe"

function Eyes({ state }: { state: MascotState }) {
  if (state === "thinking") {
    // Looking up, as if searching for the answer.
    return (
      <g className="amy-ponder">
        <rect x="47.5" y="51" width="9" height="13" rx="4.5" fill="#fff" />
        <rect x="65.5" y="51" width="9" height="13" rx="4.5" fill="#fff" />
      </g>
    )
  }
  if (state === "talking") {
    return (
      <g className="amy-happy" stroke="#fff" strokeWidth="4.2" fill="none">
        <path d="M46 62 Q51 54.5 56 62" strokeLinecap="round" />
        <path d="M64 62 Q69 54.5 74 62" strokeLinecap="round" />
      </g>
    )
  }
  return (
    <g className="amy-glance">
      <g className="amy-blink">
        <rect x="46.5" y="52" width="9" height="16" rx="4.5" fill="#fff" />
        <rect x="64.5" y="52" width="9" height="16" rx="4.5" fill="#fff" />
      </g>
    </g>
  )
}

function Mouth({ state }: { state: MascotState }) {
  if (state === "talking") {
    return (
      <g className="amy-speak">
        <path d="M53 77 Q60 78 67 77 Q65 86 60 86 Q55 86 53 77 Z" fill={FACE} />
      </g>
    )
  }
  const d =
    state === "thinking" ? "M57 81 Q61.5 79 66 80.5" : "M54 79 Q60 84 66 79"
  return (
    <path
      d={d}
      stroke={FACE}
      strokeWidth="3"
      fill="none"
      strokeLinecap="round"
    />
  )
}

/** Amy's headset: the same on every mascot, big or small. */
export function Headset() {
  return (
    <g fill={GEAR}>
      <path
        d="M23 60 Q23 17 60 17 Q97 17 97 60"
        stroke={GEAR}
        strokeWidth="5.5"
        fill="none"
        strokeLinecap="round"
      />
      <rect x="15" y="50" width="13" height="25" rx="6.5" />
      <rect x="92" y="50" width="13" height="25" rx="6.5" />
      <path
        d="M21 75 Q21 90 40 90"
        stroke={GEAR}
        strokeWidth="3.5"
        fill="none"
        strokeLinecap="round"
      />
      <circle cx="43" cy="90" r="4.5" fill={LIGHT} />
    </g>
  )
}

export function OrbDefs({ paint }: { paint: OrbPaint }) {
  return (
    <defs>
      <radialGradient id={paint.body} cx="35%" cy="28%" r="78%">
        <stop offset="0" stopColor="#e9e3ff" />
        <stop offset=".32" stopColor="#9b6dff" />
        <stop offset=".75" stopColor="#6d28d9" />
        <stop offset="1" stopColor="#3b0f7a" />
      </radialGradient>
      <radialGradient id={paint.halo} cx="50%" cy="50%" r="50%">
        <stop offset="0" stopColor="#8b5cf6" stopOpacity=".45" />
        <stop offset="1" stopColor="#8b5cf6" stopOpacity="0" />
      </radialGradient>
      <linearGradient id={paint.rim} x1="0" y1="0" x2="0" y2="1">
        <stop offset=".6" stopColor="#f0abfc" stopOpacity="0" />
        <stop offset="1" stopColor="#f0abfc" stopOpacity=".55" />
      </linearGradient>
    </defs>
  )
}

/** The soft glow around the orb. */
export function OrbHalo({ paint }: { paint: OrbPaint }) {
  return <circle cx="60" cy="62" r="54" fill={`url(#${paint.halo})`} />
}

/** The orb itself, with its pink rim. */
export function OrbBody({ paint }: { paint: OrbPaint }) {
  return (
    <>
      <circle cx="60" cy="62" r="37" fill={`url(#${paint.body})`} />
      <circle
        cx="60"
        cy="62"
        r="36"
        fill="none"
        stroke={`url(#${paint.rim})`}
        strokeWidth="2"
      />
    </>
  )
}

/**
 * Amy small, for the chat (the page header, and beside "Thinking..."): the
 * same orb and headset as the big one, with a simpler face. Its state follows
 * the answer: thinking while it waits, talking while it is read aloud.
 * The big interactive one on the welcome screen is WelcomeMascot.
 * Decorative: screen readers skip it.
 */
export function AmyMascot({
  state = "idle",
  className,
  ...props
}: React.ComponentProps<"svg"> & { state?: MascotState }) {
  const paint = useOrbPaint()
  const motion = {
    idle: "amy-float",
    thinking: "amy-tilt",
    talking: "amy-bob",
  }[state]

  return (
    <svg
      viewBox="0 0 120 120"
      overflow="visible"
      aria-hidden="true"
      className={cn("amy-mascot", className)}
      {...props}
    >
      <OrbDefs paint={paint} />
      <g className={motion}>
        <OrbHalo paint={paint} />
        {state === "thinking" && (
          <g className="amy-orbit">
            <circle cx="60" cy="10" r="3.5" fill={LIGHT} />
            <circle cx="110" cy="62" r="2.5" fill="#a78bfa" opacity=".8" />
          </g>
        )}
        <OrbBody paint={paint} />
        <Headset />
        <Eyes state={state} />
        <Mouth state={state} />
      </g>
    </svg>
  )
}
