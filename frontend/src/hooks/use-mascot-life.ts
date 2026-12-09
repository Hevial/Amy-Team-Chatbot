import * as React from "react"

import {
  approach,
  easeAmount,
  EYES,
  type FaceMood,
  mixShapes,
  MOUTHS,
  shapePath,
  timeline,
} from "@/lib/mascot"

// When the page is left alone: Amy looks around, gets drowsy, falls asleep.
const LOOK_AROUND_MS = 10_000
const DROWSY_MS = 30_000
const SLEEP_MS = 37_000
const WAKE_MS = 1_600
const DIZZY_MS = 2_000
/** Clicks within this time that make her dizzy. */
const DIZZY_CLICKS = 4
const DIZZY_WINDOW_MS = 1_500

type Phase = "awake" | "wandering" | "drowsy" | "sleeping" | "waking"
type Mood = FaceMood | "waking"

/** How long (seconds) a morph toward each mood takes, roughly. */
const SHAPE_TAU: Record<Mood, number> = {
  normal: 0.11,
  listening: 0.12,
  happy: 0.09,
  dizzy: 0.1,
  drowsy: 0.7,
  sleepy: 0.7,
  waking: 0.06,
}

/** The float when awake, slowing into breathing when asleep. */
const BODY = {
  awake: { amp: 3, period: 3.6, breathe: 0, droop: 0, tilt: 0 },
  drowsy: { amp: 1.4, period: 5, breathe: 0.012, droop: 1.8, tilt: -3 },
  sleeping: { amp: 0.5, period: 3.6, breathe: 0.028, droop: 3, tilt: -7 },
}

/** Waking: eyes half open, close again, open more, then for good. */
const WAKE_OPEN: [number, number][] = [
  [0, 0.02],
  [0.35, 0.02],
  [0.55, 0.45],
  [0.7, 0.08],
  [0.95, 0.62],
  [1.1, 0.15],
  [1.4, 1],
]

/** Where she glances when looking around, in pixels from her centre. */
const SPOTS = [
  { x: -220, y: -10 },
  { x: 220, y: -40 },
  { x: -60, y: -180 },
  { x: 160, y: 140 },
  { x: -180, y: 120 },
  { x: 0, y: 0 },
  { x: 240, y: 30 },
  { x: -120, y: -120 },
]

/** Elements Amy looks at when they are hovered or focused. */
const WATCH = "[data-amy-watch]"

function wakingMouth(t: number) {
  if (t < 0.5) return mixShapes(MOUTHS.sleepy, MOUTHS.yawn, t / 0.5)
  if (t < 1) return MOUTHS.yawn
  return mixShapes(MOUTHS.yawn, MOUTHS.normal, Math.min(1, (t - 1) / 0.5))
}

/**
 * Brings the welcome mascot to life: she follows the pointer, reacts to hover
 * and clicks, looks at what the user is doing, and dozes off when left alone.
 *
 * Everything continuous (gaze, face, breathing) is computed every frame and
 * eased toward its target, so one expression always morphs into the next.
 * The parts are found inside `wrapRef` by their `data-part` attribute.
 */
export function useMascotLife(
  wrapRef: React.RefObject<HTMLElement | null>,
  onSparkle: () => void
) {
  // The latest callback, without restarting the animation when it changes.
  const sparkleRef = React.useRef(onSparkle)
  React.useEffect(() => {
    sparkleRef.current = onSparkle
  }, [onSparkle])

  React.useEffect(() => {
    const wrap = wrapRef.current
    if (!wrap) return
    const part = <T extends Element>(name: string) =>
      wrap.querySelector<T>(`[data-part="${name}"]`)!
    const svg = part<SVGSVGElement>("svg")
    const lean = part<SVGGElement>("lean")
    const bob = part<SVGGElement>("bob")
    const fx = part<SVGGElement>("fx")
    const face = part<SVGGElement>("face")
    const eyeL = part<SVGPathElement>("eye-l")
    const eyeR = part<SVGPathElement>("eye-r")
    const mouth = part<SVGPathElement>("mouth")
    const spirals = part<SVGGElement>("spirals")
    const zzz = part<HTMLElement>("zzz")

    const reduced = window.matchMedia(
      "(prefers-reduced-motion: reduce)"
    ).matches
    const ease = (dt: number, tau: number) =>
      reduced ? 1 : easeAmount(dt, tau)

    const state = {
      phase: "awake" as Phase,
      hovering: false,
      dizzyUntil: 0,
      wakeStart: 0,
      pointer: null as { x: number; y: number } | null,
      focused: null as Element | null,
      hovered: null as Element | null,
      wander: SPOTS[5],
      blinkUntil: 0,
      nextBlink: Date.now() + 2500,
    }
    const current = {
      eye: { ...EYES.normal },
      mouth: { ...MOUTHS.normal },
      open: 1,
      spirals: 0,
      gaze: { x: 0, y: 0, rot: 0 },
      body: { ...BODY.awake },
      bobPhase: 0,
    }

    const mood = (now: number): Mood => {
      if (now < state.dizzyUntil) return "dizzy"
      if (state.phase === "sleeping") return "sleepy"
      if (state.phase === "waking") return "waking"
      if (state.phase === "drowsy") return "drowsy"
      if (state.hovering) return "happy"
      if (state.focused?.matches("textarea, input")) return "listening"
      return "normal"
    }

    // Blinks: quick when awake, slow and heavy when drowsy.
    const blinkOpen = (now: number, m: Mood) => {
      if (m !== "normal" && m !== "listening" && m !== "drowsy") return 1
      if (now > state.nextBlink) {
        const slow = m === "drowsy"
        state.blinkUntil = now + (slow ? 650 : 120)
        state.nextBlink =
          now +
          (slow ? 2200 + Math.random() * 1200 : 2500 + Math.random() * 3500)
      }
      return now < state.blinkUntil ? 0 : 1
    }

    const center = () => {
      const r = svg.getBoundingClientRect()
      return { x: r.left + r.width / 2, y: r.top + r.height * (62 / 120) }
    }

    // Where she looks, in page pixels (null: straight ahead).
    const target = (now: number) => {
      const c = center()
      if (now < state.dizzyUntil) return null
      if (state.phase === "sleeping" || state.phase === "waking") return null
      if (state.phase === "drowsy") return { x: c.x, y: c.y + 90 }
      if (state.phase === "wandering")
        return { x: c.x + state.wander.x, y: c.y + state.wander.y }
      const watched = state.focused ?? state.hovered
      if (watched) {
        const b = watched.getBoundingClientRect()
        return { x: b.left + b.width / 2, y: b.top + b.height / 2 }
      }
      return state.pointer
    }

    let frameId = 0
    let last = performance.now()
    const frame = (time: number) => {
      const dt = Math.min(0.05, (time - last) / 1000)
      last = time
      const now = Date.now()
      const m = mood(now)
      zzz.dataset.on = String(state.phase === "sleeping")

      // Face.
      const wakeT = (now - state.wakeStart) / 1000
      const eyeTarget = m === "waking" ? EYES.normal : EYES[m]
      const mouthTarget = m === "waking" ? wakingMouth(wakeT) : MOUTHS[m]
      const shapeAmount = ease(dt, SHAPE_TAU[m])
      approach(current.eye, eyeTarget, shapeAmount)
      approach(current.mouth, mouthTarget, shapeAmount)
      // Falling asleep: the lids close slowly while the eyes become arcs.
      const openTarget =
        m === "waking"
          ? timeline(WAKE_OPEN, wakeT)
          : m === "sleepy"
            ? 0
            : blinkOpen(now, m)
      const openTau = m === "sleepy" ? 0.5 : m === "drowsy" ? 0.18 : 0.035
      current.open += (openTarget - current.open) * ease(dt, openTau)
      current.spirals +=
        ((m === "dizzy" ? 1 : 0) - current.spirals) * ease(dt, 0.12)
      eyeL.setAttribute("d", shapePath(51, current.eye, current.open))
      eyeR.setAttribute("d", shapePath(69, current.eye, current.open))
      eyeL.setAttribute("stroke-width", String(current.eye.sw))
      eyeR.setAttribute("stroke-width", String(current.eye.sw))
      mouth.setAttribute("d", shapePath(60, current.mouth))
      spirals.setAttribute("opacity", current.spirals.toFixed(3))

      // Gaze: quick when following, lazy when looking around or dozing.
      let gaze = { x: 0, y: state.phase === "sleeping" ? 2 : 0, rot: 0 }
      const t = target(now)
      if (t) {
        const c = center()
        const dx = t.x - c.x
        const dy = t.y - c.y
        const d = Math.hypot(dx, dy) || 1
        const k = d / (d + 120) // close: a small move, far: up to the maximum
        gaze = {
          x: (dx / d) * k * 5.5,
          y: (dy / d) * k * 4.5,
          rot: (dx / d) * k * 5,
        }
      }
      const gazeTau =
        state.phase === "wandering"
          ? 0.32
          : state.phase === "drowsy" || state.phase === "sleeping"
            ? 0.9
            : state.phase === "waking"
              ? 0.4
              : 0.07
      approach(current.gaze, gaze, ease(dt, gazeTau))

      // Body: one bobbing motion whose depth and speed change gradually.
      const body =
        state.phase === "drowsy" || state.phase === "sleeping"
          ? BODY[state.phase]
          : BODY.awake
      const bodyTau =
        state.phase === "sleeping" ? 1.4 : state.phase === "drowsy" ? 1.6 : 0.6
      approach(current.body, body, ease(dt, bodyTau))
      if (!reduced) current.bobPhase += (dt * 2 * Math.PI) / current.body.period
      const lift = reduced
        ? 0
        : current.body.amp * (0.5 - 0.5 * Math.cos(current.bobPhase))
      const breath = reduced
        ? 0
        : current.body.breathe * Math.sin(current.bobPhase)
      bob.style.transform = `translate(0px, ${current.body.droop - lift}px) scale(${1 + breath}, ${1 - breath * 0.6})`
      lean.style.transform = `rotate(${current.gaze.rot + current.body.tilt}deg) translate(${current.gaze.x * 0.3}px, ${current.gaze.y * 0.2}px)`
      face.style.transform = `translate(${current.gaze.x}px, ${current.gaze.y}px)`

      frameId = requestAnimationFrame(frame)
    }
    frameId = requestAnimationFrame(frame)

    // One-off moves: each starts and ends at rest, so nothing jumps.
    const MOVES = ["amy-boing", "amy-wobble", "amy-stretch"]
    const play = (move: string) => {
      fx.classList.remove(...MOVES)
      void fx.getBBox() // restart the animation if it is the same one
      fx.classList.add(move)
    }
    const onMoveEnd = (event: AnimationEvent) => {
      if (event.target === fx) fx.classList.remove(...MOVES)
    }

    // Left alone: look around, get drowsy, fall asleep.
    let timers: number[] = []
    let wanderTimer = 0
    const wander = () => {
      if (state.phase !== "wandering") return
      let next = state.wander
      while (next === state.wander) {
        next = SPOTS[Math.floor(Math.random() * SPOTS.length)]
      }
      state.wander = next
      wanderTimer = window.setTimeout(wander, 1300 + Math.random() * 1100)
    }
    const schedule = () => {
      timers.forEach(clearTimeout)
      clearTimeout(wanderTimer)
      timers = [
        window.setTimeout(() => {
          state.phase = "wandering"
          wander()
        }, LOOK_AROUND_MS),
        window.setTimeout(() => {
          state.phase = "drowsy"
          state.nextBlink = Date.now() + 900
        }, DROWSY_MS),
        window.setTimeout(() => {
          state.phase = "sleeping"
        }, SLEEP_MS),
      ]
    }
    const onActivity = () => {
      if (state.phase === "waking") return
      if (state.phase === "sleeping") {
        timers.forEach(clearTimeout)
        state.phase = "waking"
        state.wakeStart = Date.now()
        play("amy-stretch")
        timers = [
          window.setTimeout(() => {
            state.phase = "awake"
            schedule()
          }, WAKE_MS),
        ]
        return
      }
      state.phase = "awake"
      schedule()
    }
    schedule()

    const onPointer = (event: PointerEvent) => {
      state.pointer = { x: event.clientX, y: event.clientY }
      onActivity()
    }
    const onPointerGone = () => {
      state.pointer = null
    }
    const onPointerOver = (event: PointerEvent) => {
      state.hovered =
        event.target instanceof Element ? event.target.closest(WATCH) : null
    }
    const onFocusIn = (event: FocusEvent) => {
      state.focused =
        event.target instanceof Element ? event.target.closest(WATCH) : null
    }
    const onFocusOut = () => {
      state.focused = null
    }

    // Reactions to her own hover and clicks.
    const onEnter = (event: PointerEvent) => {
      if (event.pointerType === "mouse") state.hovering = true
    }
    const onLeave = () => {
      state.hovering = false
    }
    const clicks: number[] = []
    let happyTimer = 0
    const onClick = () => {
      if (state.phase === "waking") return
      const now = Date.now()
      clicks.push(now)
      while (clicks.length && now - clicks[0] > DIZZY_WINDOW_MS) clicks.shift()
      if (clicks.length >= DIZZY_CLICKS) {
        clicks.length = 0
        state.dizzyUntil = now + DIZZY_MS
        play("amy-wobble")
        return
      }
      if (now < state.dizzyUntil) return
      play("amy-boing")
      sparkleRef.current()
      // On a phone there is no hover: show the happy face for a moment.
      state.hovering = true
      clearTimeout(happyTimer)
      happyTimer = window.setTimeout(() => {
        if (!wrap.matches(":hover")) state.hovering = false
      }, 900)
    }

    window.addEventListener("pointermove", onPointer)
    window.addEventListener("pointerdown", onPointer)
    window.addEventListener("keydown", onActivity)
    document.documentElement.addEventListener("pointerleave", onPointerGone)
    document.addEventListener("pointerover", onPointerOver)
    document.addEventListener("focusin", onFocusIn)
    document.addEventListener("focusout", onFocusOut)
    wrap.addEventListener("pointerenter", onEnter)
    wrap.addEventListener("pointerleave", onLeave)
    wrap.addEventListener("click", onClick)
    fx.addEventListener("animationend", onMoveEnd)

    return () => {
      cancelAnimationFrame(frameId)
      timers.forEach(clearTimeout)
      clearTimeout(wanderTimer)
      clearTimeout(happyTimer)
      window.removeEventListener("pointermove", onPointer)
      window.removeEventListener("pointerdown", onPointer)
      window.removeEventListener("keydown", onActivity)
      document.documentElement.removeEventListener(
        "pointerleave",
        onPointerGone
      )
      document.removeEventListener("pointerover", onPointerOver)
      document.removeEventListener("focusin", onFocusIn)
      document.removeEventListener("focusout", onFocusOut)
      wrap.removeEventListener("pointerenter", onEnter)
      wrap.removeEventListener("pointerleave", onLeave)
      wrap.removeEventListener("click", onClick)
      fx.removeEventListener("animationend", onMoveEnd)
    }
  }, [wrapRef])
}
