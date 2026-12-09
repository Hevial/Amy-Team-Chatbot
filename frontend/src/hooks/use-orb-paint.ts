import * as React from "react"

/** Gradient ids for one orb: unique on the page, as there is one per message. */
export function useOrbPaint() {
  const id = React.useId()
  return { body: `${id}-body`, halo: `${id}-halo`, rim: `${id}-rim` }
}

export type OrbPaint = ReturnType<typeof useOrbPaint>
