import { useEffect, useState } from 'react'

/** The Preview's video element, shared by the Cue list and timeline. */
export const player: { video: HTMLVideoElement | null } = { video: null }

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
