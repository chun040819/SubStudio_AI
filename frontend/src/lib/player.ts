import { useEffect, useState } from 'react'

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

export function usePlayhead(): number {
  const [time, setTime] = useState(0)
  useEffect(() => {
    let frame = 0
    const tick = () => {
      setTime(player.video?.currentTime ?? 0)
      frame = requestAnimationFrame(tick)
    }
    tick()
    return () => cancelAnimationFrame(frame)
  }, [])
  return time
}
