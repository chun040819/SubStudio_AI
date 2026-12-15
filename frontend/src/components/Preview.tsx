import { useI18n } from '@/lib/i18n'
import { Fragment, useEffect, useRef, useState } from 'react'
import { api, type CaptionOptions, type CaptionSpan, type CaptionSpans, type Cue, type CutInterval, type Project } from '@/api'
import { rows } from '@/lib/display'
import { formatTime } from '@/lib/format'
import { player } from '@/lib/player'
import { overlayCss } from '@/lib/style'
import { useStore } from '@/store'

const semanticStyles = {
  minimal: 'Minimal', social: 'Social', educational: 'Educational', business: 'Business', podcast: 'Podcast',
} as const
const wordEffects = {
  auto: 'Style default', none: 'None', fade: 'Fade', pop: 'Pop', colorReveal: 'Color Reveal', karaoke: 'Karaoke',
} as const

const progress = (time: number, start: number, end: number) =>
  Math.max(0, Math.min(1, (time - start) / (end - start)))

function CaptionText({ text, spans, time, start, baseColor }: {
  text: string; spans: CaptionSpan[]; time: number; start: number; baseColor: string
}) {
  // The API measures Unicode code points. JavaScript string offsets measure UTF-16.
  const characters = Array.from(text)
  const slice = (from: number, to?: number) => characters.slice(from, to).join('')
  const gradient = (color: string, share: number) => ({
    backgroundImage: `linear-gradient(to right, ${color} ${share * 100}%, ${baseColor} ${share * 100}%)`,
    backgroundClip: 'text',
    color: 'transparent',
  })
  return <>
    {spans.map(({ range, properties, effect, timing }, index) => {
      const leading = slice(spans[index - 1]?.range.end ?? 0, range.start)
      const content = slice(range.start, range.end)
      const { color, bold, scale } = properties
      const elapsed = time - start
      const pop = Math.max(0, Math.min(elapsed / 0.12, (0.26 - elapsed) / 0.14))
      return <Fragment key={range.start}>
        {leading}
        <span style={{
          color,
          fontWeight: bold ? 700 : 400,
          fontSize: `${scale * (effect === 'pop' ? 1 + 0.15 * pop : 1)}em`,
          opacity: effect === 'fade' ? progress(time, start, start + 0.22) : undefined,
          ...(effect === 'colorReveal' && timing && gradient(color, progress(time, timing.start, timing.end))),
        }}>
          {effect === 'karaoke' && timing ? <>
            {timing.words.map((word, index) => {
              const from = Math.max(word.from, range.start)
              const to = Math.min(word.to, range.end)
              const gap = slice(timing.words[index - 1]?.to ?? range.start, from)
              return <Fragment key={from}>
                {gap}<span style={gradient(color, progress(time, word.start, word.end))}>{slice(from, to)}</span>
              </Fragment>
            })}
            {slice(Math.min(timing.words.at(-1)?.to ?? range.start, range.end), range.end)}
          </> : content}
        </span>
      </Fragment>
    })}
    {slice(spans.at(-1)?.range.end ?? 0)}
  </>
}

/** The video at its own aspect ratio, with the active Cue drawn over the picture. */
export function Preview({ project, cues, cuts, captions, setCaptions }: {
  project: Project; cues: Cue[]; cuts?: CutInterval[]
  captions: CaptionOptions; setCaptions: (captions: CaptionOptions) => void
}) {
  const { t } = useI18n()
  const { width, height, codec } = project.video
  const area = useRef<HTMLDivElement>(null)
  const video = useRef<HTMLVideoElement>(null)
  const [videoSize, setVideoSize] = useState({ width: 0, height: 0 })
  const [time, setTime] = useState(0)
  const active = cues.find((cue) => time >= cue.start && time < cue.end)
  const mode = project.displayMode ?? 'original'
  const saveState = useStore((s) => s.saveState)
  const annotationJob = project.lastJob?.type === 'render' ? undefined : project.lastJob
  const key = JSON.stringify([project.revisionId, mode, captions, annotationJob?.id, annotationJob?.status])
  const [marks, setMarks] = useState<{ key: string; spans: CaptionSpans }>()
  const [preview, setPreview] = useState<{ key: string; url: string; start: number; at: number }>()
  const [clipDuration, setClipDuration] = useState(0)
  const [clipTime, setClipTime] = useState(0)
  const [clipPlaying, setClipPlaying] = useState(false)
  const [previewError, setPreviewError] = useState('')
  const [loading, setLoading] = useState(false)
  const previewRequest = useRef<AbortController>(null)
  const preciseVideo = useRef<HTMLVideoElement>(null)
  const currentPreview = saveState === 'saved' && preview?.key === key ? preview : undefined
  const precise = Boolean(currentPreview)
  const spans = active && saveState === 'saved' && marks?.key === key ? marks.spans[active.id] : undefined
  const { semanticStyle, effect } = captions

  useEffect(() => {
    if (saveState !== 'saved') return
    const controller = new AbortController()
    void api.captionSpans(project.id, mode, { semanticStyle, effect }, controller.signal)
      .then((spans) => { if (!controller.signal.aborted) setMarks({ key, spans }) })
      .catch(() => { if (!controller.signal.aborted) setMarks(undefined) })
    return () => controller.abort()
  }, [project.id, key, mode, semanticStyle, effect, saveState])

  useEffect(() => () => previewRequest.current?.abort(), [])

  useEffect(() => {
    const url = preview?.url
    return () => { if (url) URL.revokeObjectURL(url) }
  }, [preview?.url])

  async function openPrecise() {
    if (!video.current || loading) return
    const element = video.current
    const at = element.currentTime
    element.pause()
    const controller = new AbortController()
    previewRequest.current = controller
    setLoading(true)
    setPreviewError('')
    try {
      const result = await api.precisePreview(project.id, mode, captions, Math.min(at, project.video.durationSec), controller.signal)
      if (!controller.signal.aborted) {
        element.pause()
        setClipDuration(0)
        setClipTime(0)
        setClipPlaying(false)
        setPreview({ url: URL.createObjectURL(result.clip), start: result.start, key, at })
      }
    } catch (error) {
      if (!controller.signal.aborted) setPreviewError(error instanceof Error ? error.message : String(error))
    } finally {
      if (!controller.signal.aborted) setLoading(false)
    }
  }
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
      const element = preciseVideo.current ?? video.current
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
      setTime(time)
      frame = requestAnimationFrame(tick)
    }
    tick()
    return () => cancelAnimationFrame(frame)
  }, [cuts])

  return (
    <>
      <div className="flex max-w-full flex-wrap items-center justify-center gap-2 text-xs text-white">
        <label className="flex items-center gap-1">{t('Semantic Style')}
          <select className="rounded bg-neutral-800 px-2 py-1" value={semanticStyle} disabled={loading}
            onChange={(event) => { setPreview(undefined); setCaptions({ ...captions, semanticStyle: event.target.value as CaptionOptions['semanticStyle'] }) }}>
            {Object.entries(semanticStyles).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
          </select>
        </label>
        <label className="flex items-center gap-1">{t('Word effect')}
          <select className="rounded bg-neutral-800 px-2 py-1" value={effect ?? 'auto'} disabled={loading}
            onChange={(event) => {
              setPreview(undefined)
              setCaptions({ ...captions, effect: event.target.value === 'auto' ? undefined : event.target.value as CaptionOptions['effect'] })
            }}>
            {Object.entries(wordEffects).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
          </select>
        </label>
        <button type="button" className="rounded border border-white/40 px-2 py-1 disabled:opacity-50"
          disabled={loading || saveState !== 'saved'}
          onClick={() => {
            if (!currentPreview) { void openPrecise(); return }
            if (video.current && preciseVideo.current) {
              video.current.currentTime = currentPreview.start + preciseVideo.current.currentTime
            }
            setPreview(undefined)
          }}>
          {loading ? t('Rendering preview…') : precise ? t('Back to live CSS preview') : t('Preview with libass')}
        </button>
        {!precise && <span className="text-white/75">{t('Live CSS layout and animation may differ from export.')}</span>}
        {currentPreview && <span className="text-white/75">{t('Source clip starts at {time} s', { time: currentPreview.start })}</span>}
      </div>
      {previewError && <p role="alert" className="text-sm text-red-300">{previewError}</p>}
      <div ref={area} className="relative min-h-0 w-full flex-1">
        <div className="absolute inset-0 m-auto" style={videoSize}>
          {/* Native fullscreen would show the video without the overlay. */}
          <video
            ref={video}
            src={api.videoUrl(project.id)}
            className={precise ? "hidden" : "size-full"}
            controls
            controlsList="nofullscreen"
            autoPlay
            playsInline
            onError={() => setUnplayable(true)}
            onSeeking={() => {
              previewRequest.current?.abort()
              setLoading(false)
              setPreview(undefined)
            }}
          />
          {precise && currentPreview && (
            <video
              ref={preciseVideo}
              src={currentPreview.url}
              className="size-full"
              playsInline
              onTimeUpdate={(event) => setClipTime(event.currentTarget.currentTime)}
              onPlay={() => setClipPlaying(true)}
              onPause={() => setClipPlaying(false)}
              onEnded={() => setClipPlaying(false)}
              onLoadedMetadata={(event) => {
                const element = event.currentTarget
                element.currentTime = Math.min(element.duration, Math.max(0, currentPreview.at - currentPreview.start))
                element.volume = video.current?.volume ?? 1
                element.muted = video.current?.muted ?? false
                setClipDuration(element.duration)
                setClipTime(element.currentTime)
              }}
              onError={() => setPreviewError(t('This browser could not play the libass preview.'))}
            />
          )}
          {!precise && active && css && (
            <div
              className="pointer-events-none absolute inset-x-0 flex flex-col whitespace-pre-wrap"
              style={css.container}
            >
              {rows(active, mode, project.style.order).map((row) => {
                const { line, text } = css.row(row.kind)
                return (
                  <p key={row.kind} style={line}>
                    <span style={text}>
                      <CaptionText text={row.text} spans={spans?.[row.kind] ?? []}
                        time={time} start={active.start} baseColor={project.style[row.kind].color} />
                    </span>
                  </p>
                )
              })}
            </div>
          )}
        </div>
      </div>
      {currentPreview && (
        <div className="flex w-full max-w-lg items-center gap-2 text-xs text-white">
          <button type="button" className="rounded border border-white/40 px-2 py-1" disabled={!clipDuration}
            onClick={() => {
              const element = preciseVideo.current
              if (element) void (element.paused ? element.play() : element.pause())
            }}>
            {t(clipPlaying ? 'Pause' : 'Play preview')}
          </button>
          <input type="range" min={0} max={clipDuration} step="0.001" value={clipTime} className="min-w-0 flex-1"
            aria-label={t('Seek within libass preview')} disabled={!clipDuration}
            onChange={(event) => {
              const value = event.target.valueAsNumber
              if (preciseVideo.current) preciseVideo.current.currentTime = value
              setClipTime(value)
            }}
          />
          <span className="tabular-nums">{formatTime(currentPreview.start + clipTime)}</span>
        </div>
      )}
      {!precise && unplayable && (
        <p role="alert" className="text-destructive text-sm">
          {t("This browser cannot play the video's codec ({codec}).", { codec })}
        </p>
      )}
    </>
  )
}
