// The shapes of Amy's face, and the small maths that morphs one into another.
//
// Every eye and mouth is the same closed curve with different numbers, so any
// expression can blend into any other: the round eyes bend into happy arcs,
// the lids close into sleeping arcs, the smile opens into a yawn.

/**
 * A closed curve around (cx, cy), cx given when drawing.
 * - hw: half width
 * - ht / hb: how far the top edge rises and the bottom edge drops (negative:
 *   the edge bends the other way; equal edges draw a soft line)
 * - q: 0.55 round, near 1 square-ish
 */
export type Shape = {
  cy: number
  hw: number
  ht: number
  hb: number
  q: number
}

/** An eye also sets its stroke width (the round stroke softens the shape). */
export type EyeShape = Shape & { sw: number }

export type FaceMood =
  "normal" | "listening" | "happy" | "drowsy" | "sleepy" | "dizzy"

export const EYES: Record<FaceMood, EyeShape> = {
  normal: { cy: 60, hw: 3, ht: 6.5, hb: 6.5, q: 0.85, sw: 3 },
  listening: { cy: 60.5, hw: 3, ht: 6, hb: 6, q: 0.85, sw: 3 },
  happy: { cy: 62, hw: 5, ht: 5, hb: -5, q: 0.55, sw: 4.2 },
  drowsy: { cy: 60.5, hw: 3, ht: 0, hb: 4.5, q: 0.9, sw: 3 },
  sleepy: { cy: 62, hw: 5, ht: -2.5, hb: 2.5, q: 0.55, sw: 3.5 },
  dizzy: { cy: 60, hw: 0.6, ht: 0.6, hb: 0.6, q: 0.55, sw: 1.5 },
}

export const MOUTHS: Record<FaceMood | "yawn", Shape> = {
  normal: { cy: 79, hw: 6, ht: -3.2, hb: 3.2, q: 0.55 },
  listening: { cy: 80.5, hw: 1.2, ht: 1.2, hb: 1.2, q: 0.55 },
  happy: { cy: 78, hw: 5.5, ht: -0.5, hb: 6.5, q: 0.6 },
  drowsy: { cy: 80.5, hw: 4, ht: -0.6, hb: 0.6, q: 0.55 },
  sleepy: { cy: 80, hw: 0.8, ht: 0.7, hb: 0.7, q: 0.55 },
  yawn: { cy: 80, hw: 2.2, ht: 2.6, hb: 3.6, q: 0.55 },
  dizzy: { cy: 80.5, hw: 2, ht: 1.2, hb: 2, q: 0.55 },
}

const round = (n: number) => Math.round(n * 100) / 100

/**
 * The SVG path of a shape centred on `cx`. `open` (0 to 1) closes it like an
 * eyelid: both edges meet at their middle line.
 */
export function shapePath(cx: number, shape: Shape, open = 1): string {
  const { cy, hw, q } = shape
  const middle = (shape.hb - shape.ht) / 2
  const top = middle + (-shape.ht - middle) * open
  const bottom = middle + (shape.hb - middle) * open
  const p = (...xy: number[]) => xy.map(round).join(" ")
  return (
    `M${p(cx - hw, cy)}` +
    `C${p(cx - hw, cy + top * q, cx - hw * q, cy + top, cx, cy + top)}` +
    `C${p(cx + hw * q, cy + top, cx + hw, cy + top * q, cx + hw, cy)}` +
    `C${p(cx + hw, cy + bottom * q, cx + hw * q, cy + bottom, cx, cy + bottom)}` +
    `C${p(cx - hw * q, cy + bottom, cx - hw, cy + bottom * q, cx - hw, cy)}Z`
  )
}

/** The shape `t` of the way from `a` to `b`. */
export function mixShapes<T extends Record<string, number>>(
  a: T,
  b: T,
  t: number
): T {
  const mixed = { ...a }
  for (const key in b) {
    mixed[key] = (a[key] + (b[key] - a[key]) * t) as T[typeof key]
  }
  return mixed
}

/** Move every number of `current` part of the way toward `target`, in place. */
export function approach<T extends Record<string, number>>(
  current: T,
  target: T,
  amount: number
): void {
  for (const key in target) {
    current[key] = (current[key] +
      (target[key] - current[key]) * amount) as T[typeof key]
  }
}

/**
 * How far to move toward a target during `dt` seconds so that most of the way
 * is covered in about `tau` seconds, whatever the frame rate.
 */
export function easeAmount(dt: number, tau: number): number {
  return 1 - Math.exp(-dt / Math.max(tau, 0.001))
}

/** The value at time `t` of a timeline of [time, value] points (linear). */
export function timeline(points: [number, number][], t: number): number {
  if (t <= points[0][0]) return points[0][1]
  for (let i = 1; i < points.length; i++) {
    const [t1, v1] = points[i]
    const [t0, v0] = points[i - 1]
    if (t <= t1) return v0 + (v1 - v0) * ((t - t0) / (t1 - t0))
  }
  return points[points.length - 1][1]
}
