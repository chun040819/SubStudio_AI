import { useEffect, useRef, useState } from 'react'
import { api, type Cue, type Project } from '@/api'
import { rows } from '@/lib/display'
import { player } from '@/lib/player'

// Default Subtitle Style; sizes are % of video height so they match the later ASS export.
const SIZE_PCT = { original: 5, translation: 3.8 }
const COLOR = { original: '#FFFFFF', translation: '#FFE066' }
const MARGIN_PCT = 6

/** The video at its own aspect ratio, with the active Cue drawn over the picture. */
export function Preview({ project, cues }: { project: Project; cues: Cue[] }) {
  const { width, height, codec } = project.video
  const area = useRef<HTMLDivElement>(null)
  const video = useRef<HTMLVideoElement>(null)
  const [box, setBox] = useState({ width: 0, height: 0 })
  const [active, setActive] = useState<Cue | null>(null)
  const [unplayable, setUnplayable] = useState(false)

  useEffect(() => {
    const element = area.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => {
      const scale = Math.min(entry.contentRect.width / width, entry.contentRect.height / height)
      setBox({ width: width * scale, height: height * scale })
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [width, height])

  useEffect(() => {
    player.video = video.current
    // Space plays and pauses, except while typing.
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement
      if (event.code !== 'Space' || target.closest('input, textarea, select, button, [contenteditable]')) return
      event.preventDefault()
      const element = video.current
      if (element) void (element.paused ? element.play() : element.pause())
    }
    window.addEventListener('keydown', onKey)
    return () => {
      player.video = null
      window.removeEventListener('keydown', onKey)
    }
  }, [])

  // Checked every frame: `timeupdate` fires too rarely to keep captions in sync.
  useEffect(() => {
    let frame = 0
    const tick = () => {
      const time = video.current?.currentTime ?? 0
      setActive(cues.find((cue) => time >= cue.start && time < cue.end) ?? null)
      frame = requestAnimationFrame(tick)
    }
    tick()
    return () => cancelAnimationFrame(frame)
  }, [cues])

  return (
    <>
      <div ref={area} className="relative min-h-0 w-full flex-1">
        <div className="absolute inset-0 m-auto" style={box}>
          {/* Native fullscreen would show the video without the overlay. */}
          <video
            ref={video}
            src={api.videoUrl(project.id)}
            className="size-full"
            controls
            controlsList="nofullscreen"
            autoPlay
            playsInline
            onError={() => setUnplayable(true)}
          />
          {active && (
            <div
              className="pointer-events-none absolute inset-x-0 flex flex-col items-center px-[4%] text-center whitespace-pre-wrap"
              style={{
                bottom: (box.height * MARGIN_PCT) / 100,
                fontFamily: "'Noto Sans TC', sans-serif",
                lineHeight: 1.3,
                WebkitTextStroke: `${box.height / 180}px black`,
                paintOrder: 'stroke fill',
              }}
            >
              {rows(active, project.displayMode ?? 'original', project.style?.order).map((row) => (
                <p key={row.kind} style={{ fontSize: (box.height * SIZE_PCT[row.kind]) / 100, color: COLOR[row.kind] }}>
                  {row.text}
                </p>
              ))}
            </div>
          )}
        </div>
      </div>
      {unplayable && (
        <p role="alert" className="text-destructive text-sm">
          This browser cannot play the video's codec ({codec}).
        </p>
      )}
    </>
  )
}
