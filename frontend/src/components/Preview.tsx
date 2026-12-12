import { useI18n } from '@/lib/i18n'
import { useEffect, useRef, useState } from 'react'
import { api, type Cue, type CutInterval, type Project } from '@/api'
import { rows } from '@/lib/display'
import { player } from '@/lib/player'
import { overlayCss } from '@/lib/style'
import { useStore } from '@/store'

/** The video at its own aspect ratio, with the active Cue drawn over the picture. */
export function Preview({ project, cues, cuts }: { project: Project; cues: Cue[]; cuts?: CutInterval[] }) {
  const { t } = useI18n()
  const { width, height, codec } = project.video
  const area = useRef<HTMLDivElement>(null)
  const video = useRef<HTMLVideoElement>(null)
  const [videoSize, setVideoSize] = useState({ width: 0, height: 0 })
  const [active, setActive] = useState<Cue | null>(null)
  const [unplayable, setUnplayable] = useState(false)
  const layout = useStore((s) => s.styles?.layout)
  const css = layout && overlayCss(project.style, layout, videoSize)

  useEffect(() => {
    const element = area.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => {
      const scale = Math.min(entry.contentRect.width / width, entry.contentRect.height / height)
      setVideoSize({ width: width * scale, height: height * scale })
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [width, height])

  useEffect(() => {
    player.video = video.current
    // Space plays and pauses, except while typing.
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement
      if (event.defaultPrevented || event.code !== 'Space' || target.closest('input, textarea, select, button, a, summary, [contenteditable], [role=menu], [role=dialog], [role=alertdialog]')) return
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
      const element = video.current
      const time = element?.currentTime ?? 0
      const cut = cuts?.find(({ start, end }) => time >= start && time < end)
      if (cut && element && !element.paused && !element.seeking) {
        element.currentTime = cut.end
      }
      setActive(cues.find((cue) => time >= cue.start && time < cue.end) ?? null)
      frame = requestAnimationFrame(tick)
    }
    tick()
    return () => cancelAnimationFrame(frame)
  }, [cues, cuts])

  return (
    <>
      <div ref={area} className="relative min-h-0 w-full flex-1">
        <div className="absolute inset-0 m-auto" style={videoSize}>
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
          {active && css && (
            <div
              className="pointer-events-none absolute inset-x-0 flex flex-col whitespace-pre-wrap"
              style={css.container}
            >
              {rows(active, project.displayMode ?? 'original', project.style.order).map((row) => {
                const { line, text } = css.row(row.kind)
                return (
                  <p key={row.kind} style={line}>
                    <span style={text}>{row.text}</span>
                  </p>
                )
              })}
            </div>
          )}
        </div>
      </div>
      {unplayable && (
        <p role="alert" className="text-destructive text-sm">
          {t("This browser cannot play the video's codec ({codec}).", { codec })}
        </p>
      )}
    </>
  )
}
