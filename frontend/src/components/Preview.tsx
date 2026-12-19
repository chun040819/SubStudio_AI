import { type Message, useI18n } from '@/lib/i18n'
import { RangeSlider } from '@/components/fields'
import { Fragment, memo, useEffect, useRef, useState } from 'react'
import { Pause, Play, Sparkles, Undo2 } from 'lucide-react'
import { api, type CaptionOptions, type CaptionSpan, type CaptionSpans, type Cue, type CutInterval, type Project, type RowOrder, type DisplayMode, type SubtitleStyle } from '@/api'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import { rows } from '@/lib/display'
import { formatTime } from '@/lib/format'
import { attachVideo, onFrame, usePlayhead, usePlayheadValue } from '@/lib/player'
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

type OverlayCss = NonNullable<ReturnType<typeof overlayCss>>

/** Caption rows for one Cue at one moment. */
function CaptionRows({ cue, mode, order, style, css, spans, time }: {
  cue: Cue; mode: DisplayMode; order: RowOrder | undefined; style: SubtitleStyle; css: OverlayCss
  spans: CaptionSpans[string] | undefined; time: number
}) {
  return (
    <div className="pointer-events-none absolute inset-x-0 flex flex-col whitespace-pre-wrap" style={css.container}>
      {rows(cue, mode, order).map((row) => {
        const { line, text } = css.row(row.kind)
        return (
          <p key={row.kind} style={line}>
            <span style={text}>
              <CaptionText text={row.text} spans={spans?.[row.kind] ?? []}
                time={time} start={cue.start} baseColor={style[row.kind].color} />
            </span>
          </p>
        )
      })}
    </div>
  )
}

/** Re-renders every frame, but only while an animated Cue is on screen. */
function AnimatedCaption(props: Omit<Parameters<typeof CaptionRows>[0], 'time'>) {
  const time = usePlayhead()
  return <CaptionRows {...props} time={time} />
}

const animated = (spans: CaptionSpans[string] | undefined) =>
  !!spans && [...spans.original, ...spans.translation].some((span) => span.effect !== 'none')

/**
 * The active Cue drawn over the picture. It follows the shared clock and re-renders only when the
 * active Cue changes, so playing a video does not re-render the Preview around it.
 */
const CaptionOverlay = memo(function CaptionOverlay({ cues, mode, style, css, marks }: {
  cues: Cue[]; mode: DisplayMode; style: SubtitleStyle; css: OverlayCss; marks: CaptionSpans | undefined
}) {
  const activeId = usePlayheadValue((time) => cues.find((cue) => time >= cue.start && time < cue.end)?.id)
  const cue = activeId === undefined ? undefined : cues.find((item) => item.id === activeId)
  if (!cue) return null
  const spans = marks?.[cue.id]
  const props = { cue, mode, order: style.order, style, css, spans }
  return animated(spans) ? <AnimatedCaption {...props} /> : <CaptionRows {...props} time={cue.start + 1} />
})

function OptionSelect({ label, value, options, disabled, onChange }: {
  label: string; value: string; options: Record<string, Message>; disabled: boolean; onChange: (value: string) => void
}) {
  const { t } = useI18n()
  return (
    <label className="flex items-center gap-1.5">
      <span className="text-muted-foreground">{label}</span>
      <Select value={value} disabled={disabled} onValueChange={onChange}>
        <SelectTrigger size="sm" aria-label={label} className="min-w-28">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {Object.entries(options).map(([option, name]) => (
            <SelectItem key={option} value={option}>{t(name)}</SelectItem>
          ))}
        </SelectContent>
      </Select>
    </label>
  )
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
  const currentMarks = saveState === 'saved' && marks?.key === key ? marks.spans : undefined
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
    const detachVideo = video.current ? attachVideo(video.current) : undefined
    // Space plays and pauses, except while typing.
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement
      if (event.defaultPrevented || event.code !== 'Space' || target.closest('input, textarea, select, button, a, summary, [contenteditable], [role=menu], [role=dialog], [role=alertdialog], [role=combobox]')) return
      event.preventDefault()
      const element = preciseVideo.current ?? video.current
      if (element) void (element.paused ? element.play() : element.pause())
    }
    window.addEventListener('keydown', onKey)
    return () => {
      detachVideo?.()
      window.removeEventListener('keydown', onKey)
    }
  }, [])

  // Hop over cuts while playing. The shared clock ticks per frame only during playback.
  useEffect(() => {
    if (!cuts?.length) return
    return onFrame((time, element) => {
      if (!element || element.paused || element.seeking) return
      const cut = cuts.find(({ start, end }) => time >= start && time < end)
      if (cut) element.currentTime = cut.end
    })
  }, [cuts])

  return (
    <div className="dark flex min-h-0 w-full flex-1 flex-col items-center gap-2 text-stage-foreground">
      {previewError && <p role="alert" className="text-destructive text-sm">{previewError}</p>}
      <div ref={area} className="relative min-h-0 w-full flex-1">
        <div className="absolute inset-0 m-auto" style={videoSize}>
          {/* Native fullscreen would show the video without the overlay. */}
          <video
            ref={video}
            src={api.videoUrl(project.id)}
            className={precise ? 'hidden' : 'size-full'}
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
          {!precise && css && (
            <CaptionOverlay cues={cues} mode={mode} style={project.style} css={css} marks={currentMarks} />
          )}
        </div>
      </div>
      {currentPreview && (
        <div className="flex w-full max-w-lg items-center gap-2 text-xs">
          <Button size="sm" variant="secondary" disabled={!clipDuration}
            onClick={() => {
              const element = preciseVideo.current
              if (element) void (element.paused ? element.play() : element.pause())
            }}>
            {clipPlaying ? <Pause /> : <Play />}
            {t(clipPlaying ? 'Pause' : 'Play preview')}
          </Button>
          <div className={`min-w-0 flex-1 ${clipDuration ? '' : 'pointer-events-none opacity-50'}`}>
            <RangeSlider label={t('Seek within libass preview')} showValue={false}
              min={0} max={clipDuration || 1} step={0.001} value={clipTime}
              onChange={(value) => {
                if (preciseVideo.current) preciseVideo.current.currentTime = value
                setClipTime(value)
              }}
            />
          </div>
          <span className="tabular-nums">{formatTime(currentPreview.start + clipTime)}</span>
        </div>
      )}
      {!precise && unplayable && (
        <p role="alert" className="text-destructive text-sm">
          {t("This browser cannot play the video's codec ({codec}).", { codec })}
        </p>
      )}
      <div role="toolbar" aria-label={t('Caption preview')}
        className="flex w-full flex-wrap items-center justify-center gap-x-3 gap-y-2 rounded-lg bg-card/60 px-3 py-2 text-xs">
        <OptionSelect label={t('Semantic Style')} value={semanticStyle} disabled={loading} options={semanticStyles}
          onChange={(value) => { setPreview(undefined); setCaptions({ ...captions, semanticStyle: value as CaptionOptions['semanticStyle'] }) }} />
        <OptionSelect label={t('Word effect')} value={effect ?? 'auto'} disabled={loading} options={wordEffects}
          onChange={(value) => {
            setPreview(undefined)
            setCaptions({ ...captions, effect: value === 'auto' ? undefined : value as CaptionOptions['effect'] })
          }} />
        <Button size="sm" variant={precise ? 'secondary' : 'outline'}
          disabled={loading || saveState !== 'saved'}
          onClick={() => {
            if (!currentPreview) { void openPrecise(); return }
            if (video.current && preciseVideo.current) {
              video.current.currentTime = currentPreview.start + preciseVideo.current.currentTime
            }
            setPreview(undefined)
          }}>
          {loading ? <Spinner /> : precise ? <Undo2 /> : <Sparkles />}
          {loading ? t('Rendering preview…') : precise ? t('Back to live CSS preview') : t('Preview with libass')}
        </Button>
        <span className="text-muted-foreground">
          {currentPreview
            ? t('Source clip starts at {time} s', { time: currentPreview.start })
            : t('Live CSS layout and animation may differ from export.')}
        </span>
      </div>
    </div>
  )
}
