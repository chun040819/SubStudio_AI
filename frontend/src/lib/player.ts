import { useEffect, useLayoutEffect, useRef, useState } from 'react'

/** The Preview's video element, shared by the Cue list and timeline. */
export const player: { video: HTMLVideoElement | null } = { video: null }

/**
 * The Preview plays the original file and hops over cuts by seeking, so `currentTime` is always
 * Source Time, never time on the cut timeline. The Assistant's `playheadUs` and seeks rely on that.
 */
export const sourceUs = (): number | undefined =>
  player.video ? Math.round(player.video.currentTime * 1_000_000) : undefined

export function seekSourceUs(us: number) {
  if (player.video) player.video.currentTime = us / 1_000_000
}

// One frame loop serves every subscriber, and it calls them only when the playhead has moved.
const listeners = new Set<(time: number) => void>()
let frame = 0
let lastTime = Number.NaN

function tick() {
  const time = player.video?.currentTime ?? 0
  if (time !== lastTime) {
    lastTime = time
    for (const listener of listeners) listener(time)
  }
  frame = requestAnimationFrame(tick)
}

function onPlayhead(listener: (time: number) => void) {
  if (!listeners.size) frame = requestAnimationFrame(tick)
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
    if (!listeners.size) cancelAnimationFrame(frame)
  }
}

/**
 * The playhead in Source Time, read every frame. The caller re-renders on every frame while the video
 * plays, so keep it in small leaf components; large lists should use `usePlayheadValue` instead.
 */
export function usePlayhead(): number {
  return usePlayheadValue((time) => time)
}

/**
 * Something derived from the playhead, such as the active Cue's ID. It is checked every frame, but the
 * caller re-renders only when the derived value changes, not on every frame of playback.
 */
export function usePlayheadValue<T>(select: (time: number) => T): T {
  const [value, setValue] = useState(() => select(player.video?.currentTime ?? 0))
  const check = useRef<(time: number) => void>(() => {})
  // Also runs after each render: a new selector can give a new value while the playhead stands still.
  useLayoutEffect(() => {
    check.current = (time) => {
      const next = select(time)
      if (!Object.is(next, value)) setValue(() => next)
    }
    check.current(player.video?.currentTime ?? 0)
  })
  useEffect(() => onPlayhead((time) => check.current(time)), [])
  return value
}
