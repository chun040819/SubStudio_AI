import { useEffect, useLayoutEffect, useReducer, useRef } from 'react'

/** The Preview's video element, shared by the Cue list and timeline. Set it with `attachVideo`. */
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

type FrameListener = (time: number, video: HTMLVideoElement | null) => void

// One clock for the whole app. It ticks every animation frame only while the video plays; a
// paused video ticks once per seek, pause or load, so an idle editor runs no frame loop at all.
const listeners = new Set<FrameListener>()
let frame = 0

function tick() {
  frame = 0
  const video = player.video
  const time = video?.currentTime ?? 0
  for (const listener of listeners) listener(time, video)
  if (video && !video.paused && !video.ended && listeners.size) frame = requestAnimationFrame(tick)
}

function wake() {
  if (!frame && listeners.size) frame = requestAnimationFrame(tick)
}

const wakingEvents = ['play', 'playing', 'pause', 'seeking', 'seeked', 'timeupdate', 'loadedmetadata', 'emptied', 'ratechange'] as const

/** Makes `video` the shared player. Returns the detach function. */
export function attachVideo(video: HTMLVideoElement): () => void {
  player.video = video
  for (const name of wakingEvents) video.addEventListener(name, wake)
  wake()
  return () => {
    for (const name of wakingEvents) video.removeEventListener(name, wake)
    if (player.video === video) player.video = null
    wake()
  }
}

/** Calls `listener` every frame while the video plays, and once after each seek, pause or load. */
export function onFrame(listener: FrameListener): () => void {
  listeners.add(listener)
  wake()
  return () => {
    listeners.delete(listener)
  }
}

/**
 * The playhead in Source Time. The caller re-renders on every frame while the video plays, so keep it
 * in small leaf components; large lists should use `usePlayheadValue` instead.
 */
export function usePlayhead(): number {
  return usePlayheadValue((time) => time)
}

/**
 * Something derived from the playhead, such as the active Cue's ID. It is checked every frame, but the
 * caller re-renders only when the derived value changes, not on every frame of playback.
 */
export function usePlayheadValue<T>(select: (time: number) => T): T {
  const [, rerender] = useReducer((count: number) => count + 1, 0)
  // Derived during render, so new inputs (such as edited Cues) apply at once even while paused.
  const value = select(player.video?.currentTime ?? 0)
  const latest = useRef(select)
  const shown = useRef(value)
  useLayoutEffect(() => {
    latest.current = select
    shown.current = value
  })
  useEffect(() => onFrame((time) => {
    if (!Object.is(latest.current(time), shown.current)) rerender()
  }), [])
  return value
}
