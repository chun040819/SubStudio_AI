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
  const latest = useRef(select)
  const [value, setValue] = useState(() => select(player.video?.currentTime ?? 0))
  const shown = useRef(value)
  useLayoutEffect(() => {
    latest.current = select
  })
  useEffect(() => {
    let frame = 0
    const tick = () => {
      const next = latest.current(player.video?.currentTime ?? 0)
      if (!Object.is(next, shown.current)) {
        shown.current = next
        setValue(() => next)
      }
      frame = requestAnimationFrame(tick)
    }
    tick()
    return () => cancelAnimationFrame(frame)
  }, [])
  return value
}
