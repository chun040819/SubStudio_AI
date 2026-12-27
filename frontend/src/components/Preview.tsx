import { useI18n } from '@/lib/i18n'
import { AppButton } from '@/components/AppButton'
import { RangeSlider, SelectField } from '@/components/fields'
import { Group } from '@/components/ToolRow'
import { Fragment, memo, useEffect, useRef, useState } from 'react'
import { api, type CaptionOptions, type CaptionSpan, type CaptionSpans, type Cue, type CutInterval, type Project } from '@/api'
import { rows } from '@/lib/display'
import { formatTime } from '@/lib/format'
import { attachVideo, usePlayheadValue } from '@/lib/player'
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

/** Which words the captions emphasise and how they move; shown in the Style section. */
export function CaptionMotion({ captions, setCaptions }: { captions: CaptionOptions; setCaptions: (captions: CaptionOptions) => void }) {
  const { t } = useI18n()
  return (
    <Group form title={t('Emphasis and motion')} footnote={t('Live CSS layout and animation may differ from export.')}>
      <SelectField label={t('Semantic Style')} value={captions.semanticStyle}
        onChange={(value) => setCaptions({ ...captions, semanticStyle: value as CaptionOptions['semanticStyle'] })}
        options={Object.entries(semanticStyles).map(([value, label]) => ({ value, label: t(label) }))} />
      <SelectField label={t('Word effect')} value={captions.effect ?? 'auto'}
        onChange={(value) => setCaptions({ ...captions, effect: value === 'auto' ? undefined : value as CaptionOptions['effect'] })}
        options={Object.entries(wordEffects).map(([value, label]) => ({ value, label: t(label) }))} />
    </Group>
  )
}

/**
 * The active Cue over the picture. Only this leaf follows the playhead: it re-renders when the Cue
 * changes, and on every frame only while the Cue has animated words.
 */
const CaptionOverlay = memo(function CaptionOverlay({ project, cues, marks, videoSize }: {
  project: Project; cues: Cue[]; marks?: CaptionSpans; videoSize: { width: number; height: number }
}) {
  const layout = useStore((s) => s.styles?.layout)
  const mode = project.displayMode ?? 'original'
  const activeId = usePlayheadValue((time) => cues.find((cue) => time >= cue.start && time < cue.end)?.id)
  const active = cues.find((cue) => cue.id === activeId)
  const spans = active && marks?.[active.id]
  const animated = !!spans && [...(spans.original ?? []), ...(spans.translation ?? [])].some(({ effect }) => effect !== 'none')
  const time = usePlayheadValue((now) => animated ? now : 0)
  if (!active || !layout) return null
  const css = overlayCss(project.style, layout, videoSize)
  return (
    <div className="pointer-events-none absolute inset-x-0 flex flex-col whitespace-pre-wrap" style={css.container}>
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
  )
})

/** The video at its own aspect ratio, with the active Cue drawn over the picture. */
export function Preview({ project, cues, cuts, captions }: {
  project: Project; cues: Cue[]; cuts?: CutInterval[]; captions: CaptionOptions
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
  const spans = saveState === 'saved' && marks?.key === key ? marks.spans : undefined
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
    const detach = video.current ? attachVideo(video.current) : undefined
    // Space plays and pauses, except while typing.
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement
      if (event.defaultPrevented || event.code !== 'Space' || target.closest('input, textarea, select, button, a, summary, [contenteditable], dialog, [role=menu], [role=dialog], [role=alertdialog]')) return
      event.preventDefault()
      const element = preciseVideo.current ?? video.current
      if (element) void (element.paused ? element.play() : element.pause())
    }
    window.addEventListener('keydown', onKey)
    return () => {
      detach?.()
      window.removeEventListener('keydown', onKey)
    }
  }, [])

  // Hop over cuts. Checked every frame because `timeupdate` fires too rarely, and only while playing.
  useEffect(() => {
    const element = video.current
    if (!element || !cuts?.length) return
    let frame = 0
    const tick = () => {
      const time = element.currentTime
      const cut = cuts.find(({ start, end }) => time >= start && time < end)
      if (cut && !element.seeking) element.currentTime = cut.end
      frame = requestAnimationFrame(tick)
    }
    const start = () => {
      cancelAnimationFrame(frame)
      if (!element.paused) tick()
    }
    const stop = () => cancelAnimationFrame(frame)
    start()
    element.addEventListener('play', start)
    element.addEventListener('pause', stop)
    return () => {
      stop()
      element.removeEventListener('play', start)
      element.removeEventListener('pause', stop)
    }
  }, [cuts])

  return (
    <>
      {previewError && <p role="alert" className="ap-box text-destructive text-sm">{previewError}</p>}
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
          {!precise && <CaptionOverlay project={project} cues={cues} marks={spans} videoSize={videoSize} />}
        </div>
      </div>
      {currentPreview && (
        <div className="ap-stage-bar w-full max-w-lg">
          <AppButton disabled={!clipDuration}
            onClick={() => {
              const element = preciseVideo.current
              if (element) void (element.paused ? element.play() : element.pause())
            }}>
            {t(clipPlaying ? 'Pause' : 'Play preview')}
          </AppButton>
          <div className="min-w-0 flex-1">
            <RangeSlider label={t('Seek within libass preview')} showValue={false} disabled={!clipDuration}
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
      <div className="ap-stage-bar">
        <AppButton
          disabled={loading || saveState !== 'saved'}
          onClick={() => {
            if (!currentPreview) { void openPrecise(); return }
            if (video.current && preciseVideo.current) {
              video.current.currentTime = currentPreview.start + preciseVideo.current.currentTime
            }
            setPreview(undefined)
          }}>
          {loading ? t('Rendering preview…') : precise ? t('Back to live CSS preview') : t('Preview with libass')}
        </AppButton>
        {currentPreview && <span>{t('Source clip starts at {time} s', { time: currentPreview.start })}</span>}
      </div>
      {!precise && unplayable && (
        <p role="alert" className="ap-box text-destructive text-sm">
          {t("This browser cannot play the video's codec ({codec}).", { codec })}
        </p>
      )}
    </>
  )
}
