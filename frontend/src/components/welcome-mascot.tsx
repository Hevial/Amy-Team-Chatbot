import * as React from "react"

import { Headset, OrbBody, OrbDefs, OrbHalo } from "@/components/amy-mascot"
import { useMascotLife } from "@/hooks/use-mascot-life"
import { useOrbPaint } from "@/hooks/use-orb-paint"
import { EYES, MOUTHS, shapePath } from "@/lib/mascot"
import { cn } from "@/lib/utils"

const SPIRAL =
  "m-1.5 0 a1.5 1.5 0 1 1 3 0 a3.5 3.5 0 1 1 -7 0 a5.5 5.5 0 1 1 11 0"
const SPARKS_PER_BURST = 7

type Spark = { id: number; dx: number; dy: number; turn: number; size: number }

let lastSparkId = 0

function burst(): Spark[] {
  return Array.from({ length: SPARKS_PER_BURST }, (_, i) => {
    const angle = (Math.PI * 2 * i) / SPARKS_PER_BURST + Math.random() * 0.5
    const distance = 70 + Math.random() * 25
    lastSparkId += 1
    return {
      id: lastSparkId,
      dx: Math.cos(angle) * distance,
      dy: Math.sin(angle) * distance,
      turn: Math.random() * 180 - 90,
      size: 10 + Math.random() * 8,
    }
  })
}

/**
 * Amy with her headset, alive: she follows the pointer, smiles on hover,
 * bounces when clicked, watches what the user types, and dozes off when left
 * alone (see useMascotLife). Elements marked `data-amy-watch` catch her eye.
 * Decorative: screen readers skip it.
 */
export function WelcomeMascot({ className }: { className?: string }) {
  const wrapRef = React.useRef<HTMLDivElement>(null)
  const paint = useOrbPaint()
  const [sparks, setSparks] = React.useState<Spark[]>([])
  const sparkle = React.useCallback(
    () => setSparks((previous) => [...previous, ...burst()]),
    []
  )
  useMascotLife(wrapRef, sparkle)

  return (
    <div
      ref={wrapRef}
      aria-hidden="true"
      className={cn("amy-life relative cursor-pointer select-none", className)}
    >
      <svg
        data-part="svg"
        viewBox="0 0 120 120"
        overflow="visible"
        className="size-full"
      >
        <OrbDefs paint={paint} />
        <g data-part="lean">
          <g data-part="bob">
            <g data-part="fx">
              <OrbHalo paint={paint} />
              <OrbBody paint={paint} />
              <Headset />
              {/* One eye shape and one mouth shape, morphed every frame. Fill
                  and a round stroke of the same color: a flat shape draws as a
                  soft line (a smile, a closed eye). */}
              <g data-part="face">
                <path
                  data-part="eye-l"
                  d={shapePath(51, EYES.normal)}
                  strokeWidth={EYES.normal.sw}
                  fill="#fff"
                  stroke="#fff"
                  strokeLinejoin="round"
                />
                <path
                  data-part="eye-r"
                  d={shapePath(69, EYES.normal)}
                  strokeWidth={EYES.normal.sw}
                  fill="#fff"
                  stroke="#fff"
                  strokeLinejoin="round"
                />
                <g data-part="spirals" opacity="0">
                  {[51, 69].map((x) => (
                    <path
                      key={x}
                      className="amy-spiral"
                      d={`M${x} 60 ${SPIRAL}`}
                      stroke="#fff"
                      strokeWidth="2"
                      fill="none"
                      strokeLinecap="round"
                    />
                  ))}
                </g>
                <path
                  data-part="mouth"
                  d={shapePath(60, MOUTHS.normal)}
                  fill="#2a1145"
                  stroke="#2a1145"
                  strokeWidth="3"
                  strokeLinejoin="round"
                />
              </g>
            </g>
          </g>
        </g>
      </svg>
      <div
        data-part="zzz"
        className="pointer-events-none absolute top-[8%] left-[69%] font-extrabold text-chart-1"
      >
        <span className="absolute text-[19px]">z</span>
        <span className="absolute text-2xl">z</span>
        <span className="absolute text-[29px]">z</span>
      </div>
      {sparks.map((spark) => (
        <span
          key={spark.id}
          className="amy-spark pointer-events-none absolute top-[52%] left-1/2 text-chart-1"
          style={
            {
              "--dx": `${spark.dx}px`,
              "--dy": `${spark.dy}px`,
              "--r": `${spark.turn}deg`,
              fontSize: spark.size,
            } as React.CSSProperties
          }
          onAnimationEnd={() =>
            setSparks((previous) => previous.filter((s) => s.id !== spark.id))
          }
        >
          ✦
        </span>
      ))}
    </div>
  )
}
