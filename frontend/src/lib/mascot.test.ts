import { describe, expect, it } from "vitest"

import {
  approach,
  easeAmount,
  EYES,
  mixShapes,
  MOUTHS,
  shapePath,
  timeline,
} from "./mascot"

// The y of every point the path passes through or pulls toward.
function ys(path: string): number[] {
  const numbers = path.match(/-?\d+(\.\d+)?/g)!.map(Number)
  return numbers.filter((_, i) => i % 2 === 1)
}

describe("shapePath", () => {
  it("spans the shape's width and height", () => {
    const path = shapePath(51, EYES.normal)
    expect(path.startsWith("M48 60")).toBe(true)
    expect(Math.min(...ys(path))).toBe(53.5)
    expect(Math.max(...ys(path))).toBe(66.5)
  })

  it("closes into a flat line when the eye shuts", () => {
    expect(new Set(ys(shapePath(51, EYES.normal, 0)))).toEqual(new Set([60]))
  })

  it("leaves a shape that is already a line as it is when it blinks", () => {
    expect(shapePath(51, EYES.happy, 0)).toBe(shapePath(51, EYES.happy, 1))
  })

  it("draws every mood with the same commands, so they can morph", () => {
    const commands = (path: string) => path.replace(/[-\d. ]+/g, "")
    const all = [...Object.values(EYES), ...Object.values(MOUTHS)]
    for (const shape of all) {
      expect(commands(shapePath(60, shape))).toBe("MCCCCZ")
    }
  })
})

describe("mixShapes", () => {
  it("goes from one shape to the other", () => {
    expect(mixShapes(EYES.normal, EYES.happy, 0)).toEqual(EYES.normal)
    expect(mixShapes(EYES.normal, EYES.happy, 1)).toEqual(EYES.happy)
    expect(mixShapes(EYES.normal, EYES.happy, 0.5).hw).toBe(4)
  })
})

describe("approach", () => {
  it("moves part of the way, in place", () => {
    const current = { x: 0, y: 10 }
    approach(current, { x: 10, y: 0 }, 0.25)
    expect(current).toEqual({ x: 2.5, y: 7.5 })
  })
})

describe("easeAmount", () => {
  it("covers the same distance whatever the frame rate", () => {
    const fast = 1 - (1 - easeAmount(1 / 120, 0.2)) ** 120
    const slow = 1 - (1 - easeAmount(1 / 30, 0.2)) ** 30
    expect(fast).toBeCloseTo(slow, 10)
  })

  it("jumps straight there when tau is zero", () => {
    expect(easeAmount(0.016, 0)).toBeCloseTo(1)
  })
})

describe("timeline", () => {
  const points: [number, number][] = [
    [0, 0],
    [1, 10],
    [2, 0],
  ]

  it.each([
    [-1, 0],
    [0.5, 5],
    [1, 10],
    [1.5, 5],
    [3, 0],
  ])("at %s is %s", (t, value) => {
    expect(timeline(points, t)).toBe(value)
  })
})
