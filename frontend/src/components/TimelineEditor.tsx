import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import { Eraser, Layers, Play, Repeat, Target, ZoomIn, ZoomOut } from 'lucide-react'
import { SelectField, TextField } from '@/components/fields'
import { api, type Cue, type CutInterval, type Draft, type Project, type TimelineImpact, type Waveform } from '@/api'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'
import { Toggle } from '@/components/ui/toggle'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import type { useDrafts } from '@/lib/drafts'
import { timelineWarnings } from '@/lib/timeline-warnings'
import { formatTime } from '@/lib/format'
import { useI18n, type Message } from '@/lib/i18n'
import { onFrame, player, usePlayhead } from '@/lib/player'
import {
  clamp, fromBase, mergeCuts, mergeRanges, rangeProblem, toBase, type Range, type TimeBase,
} from '@/lib/timeline'

type Action = 'remove' | 'keep' | 'restore'
type Edge = 'start' | 'end'

const HEIGHT = 80
const US = 1_000_000
const MIN_ZOOM = 1
const MAX_ZOOM = 64
const PEAKS_PER_SECOND = 20
const PROBLEMS: Record<NonNullable<ReturnType<typeof rangeProblem>>, Message> = {
  INVALID_NUMBER: 'Enter a valid time',
  ORDER: 'The start must be before the end',
  BOUNDS: 'The range must lie inside the video',
}

const toEdit = (action: Action, ranges: Range[]) => ({
  action,
  timeBase: 'source' as const,
  ranges: mergeRanges(ranges).map(({ start, end }) => ({ startUs: Math.round(start * US), endUs: Math.round(end * US) })),
})

const Wave = memo(function Wave({ peaks, width }: { peaks: number[]; width: number }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const element = canvas.current
    const context = element?.getContext('2d')
    if (!element || !context) return
    context.clearRect(0, 0, element.width, element.height)
    context.fillStyle = getComputedStyle(element).color
    const mid = HEIGHT / 2
    const step = width / Math.max(peaks.length, 1)
    peaks.forEach((peak, index) => {
      const half = Math.max(1, peak * mid)
      context.fillRect(index * step, mid - half, Math.max(1, step - 0.5), half * 2)
    })
  }, [peaks, width])
  return <canvas ref={canvas} aria-hidden="true" width={Math.round(width)} height={HEIGHT} className="absolute inset-0 text-muted-foreground/60" />
})

/** The playhead line. It moves every frame, so it re-renders alone rather than the whole timeline. */
function PlayheadLine({ pps }: { pps: number }) {
  const time = usePlayhead()
  return <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 w-0.5 bg-foreground" style={{ left: time * pps }} />
}

function PlayheadTime({ cuts, base }: { cuts: CutInterval[]; base: TimeBase }) {
  const time = usePlayhead()
  return formatTime(toBase(cuts, base, time))
}

/**
 * The Cue blocks. Memoized so dragging a selection or moving the playhead does not re-render
 * hundreds of buttons; it changes only with the Cues, the zoom or the picked Cues.
 */
const CueTrack = memo(function CueTrack({ cues, selected, pps, onPick }: {
  cues: Cue[]; selected: string[]; pps: number; onPick: (cue: Cue, extend: boolean) => void
}) {
  const { t } = useI18n()
  return cues.map((cue) => {
    const picked = selected.includes(cue.id)
    return (
      <button
        key={cue.id}
        type="button"
        aria-pressed={picked}
        aria-label={t('Cue {text}', { text: cue.text })}
        title={cue.text}
        className={`absolute bottom-0 h-5 min-w-px truncate rounded-sm border px-0.5 text-left text-[10px] ${
          picked ? 'border-primary bg-primary text-primary-foreground' : 'border-primary/50 bg-primary/25 text-foreground'
        }`}
        style={{ left: cue.start * pps, width: Math.max(1, (cue.end - cue.start) * pps) }}
        onPointerDown={(event) => event.stopPropagation()}
        onClick={(event) => onPick(cue, event.shiftKey || event.metaKey || event.ctrlKey)}
      >
        {cue.text}
      </button>
    )
  })
})

function TimeField({ label, value, disabled, onCommit }: {
  label: string; value: number; disabled: boolean; onCommit: (seconds: number) => void
}) {
  const shown = value.toFixed(3)
  const [text, setText] = useState(shown)
  const [focused, setFocused] = useState(false)
  useEffect(() => { if (!focused) setText(shown) }, [shown, focused])
  const commit = () => {
    setFocused(false)
    const parsed = text.trim() === '' ? Number.NaN : Number(text)
    if (parsed === value) setText(shown)
    onCommit(parsed)
  }
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-sm font-medium">{label}</span>
      <TextField
        inputMode="decimal"
        className="w-28 tabular-nums"
        value={text}
        disabled={disabled}
        onFocus={() => setFocused(true)}
        onValueChange={(value) => setText(value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === 'Enter') event.currentTarget.blur()
          if (event.key === 'Escape') { setText(shown); event.currentTarget.blur() }
        }}
      />
    </label>
  )
}

export function TimelineEditor({ project, cues, cuts, drafts, locked, onAssistantRange }: {
  project: Project
  cues: Cue[]
  /** Every cut applied to playback: committed plus the active draft's. */
  cuts: CutInterval[]
  drafts: ReturnType<typeof useDrafts>
  locked: boolean
  onAssistantRange?: (range: { startUs: number; endUs: number; timeBase: 'source' }) => void
}) {
  const { t } = useI18n()
  const duration = project.video.durationSec
  const scroller = useRef<HTMLDivElement>(null)
  const [viewWidth, setViewWidth] = useState(0)
  const [zoom, setZoom] = useState(MIN_ZOOM)
  const [base, setBase] = useState<TimeBase>('preview')
  const [wave, setWave] = useState<Waveform | null>(null)
  const [waveError, setWaveError] = useState<string | null>(null)
  // The selection lives in Source Time, so switching time base never loses it.
  const [ranges, setRanges] = useState<Range[]>([])
  const [selectedCues, setSelectedCues] = useState<string[]>([])
  const [action, setAction] = useState<Action>('remove')
  const [loop, setLoop] = useState(false)
  const [impact, setImpact] = useState<TimelineImpact | null>(null)
  const [impactError, setImpactError] = useState<string | null>(null)
  const [staged, setStaged] = useState(false)
  const merged = useMemo(() => mergeCuts(cuts), [cuts])
  const drag = useRef<{ mode: 'new' | Edge; anchor: number; moved: boolean; x: number } | null>(null)

  useEffect(() => {
    const element = scroller.current
    if (!element) return
    const observer = new ResizeObserver(() => setViewWidth(element.clientWidth))
    observer.observe(element)
    setViewWidth(element.clientWidth)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!project.video.hasAudio) return
    const controller = new AbortController()
    setWaveError(null)
    api.readWaveform(project.id, clamp(Math.ceil(duration * PEAKS_PER_SECOND), 100, 8000), controller.signal).then(
      setWave,
      (reason: Error) => { if (!controller.signal.aborted) setWaveError(reason.message) },
    )
    return () => controller.abort()
    // The peaks come from the source file, which edits never change, so a new revision needs no refetch.
  }, [project.id, project.video.hasAudio, duration])

  const width = Math.max(viewWidth, 1) * zoom
  const pps = width / Math.max(duration, 0.001)
  const x = (seconds: number) => seconds * pps
  const single = ranges.length === 1 ? ranges[0] : null
  const problem = ranges.map((range) => rangeProblem(range, duration)).find(Boolean) ?? null

  // Preview what the edit would do, without staging it.
  const key = JSON.stringify([project.id, project.revisionId, action, ranges, merged])
  useEffect(() => {
    setStaged(false)
    if (!ranges.length || problem) { setImpact(null); setImpactError(null); return }
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      api.timelineImpact(project.id, toEdit(action, ranges), controller.signal).then(
        (result) => { setImpact(result); setImpactError(null) },
        (reason: Error) => { if (!controller.signal.aborted) { setImpact(null); setImpactError(reason.message) } },
      )
    }, 150)
    return () => { controller.abort(); window.clearTimeout(timer) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  // Loop the selection while it plays. The shared clock ticks per frame only during playback.
  const region = loop && single && !problem ? single : null
  const regionStart = region?.start
  const regionEnd = region?.end
  useEffect(() => {
    if (regionStart === undefined || regionEnd === undefined) return
    return onFrame((time, video) => {
      if (video && !video.paused && (time >= regionEnd || time < regionStart - 0.05)) video.currentTime = regionStart
    })
  }, [regionStart, regionEnd])

  const seek = (seconds: number) => {
    if (player.video) player.video.currentTime = clamp(seconds, 0, duration)
  }
  const sourceAt = (event: { clientX: number }) => {
    const box = scroller.current
    if (!box) return 0
    return clamp((event.clientX - box.getBoundingClientRect().left + box.scrollLeft) / pps, 0, duration)
  }

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.button !== 0 || locked) return
    const at = sourceAt(event)
    const target = event.target as HTMLElement
    const edge = target.dataset.edge as Edge | undefined
    if (edge && single) drag.current = { mode: edge, anchor: edge === 'start' ? single.end : single.start, moved: false, x: event.clientX }
    else drag.current = { mode: 'new', anchor: at, moved: false, x: event.clientX }
    event.currentTarget.setPointerCapture(event.pointerId)
  }
  const onPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const current = drag.current
    if (!current) return
    if (!current.moved && Math.abs(event.clientX - current.x) < 3) return
    current.moved = true
    const at = sourceAt(event)
    setSelectedCues([])
    setRanges([{ start: Math.min(current.anchor, at), end: Math.max(current.anchor, at) }])
  }
  const onPointerUp = (event: ReactPointerEvent<HTMLDivElement>) => {
    const current = drag.current
    drag.current = null
    if (current && !current.moved && current.mode === 'new') seek(sourceAt(event))
  }

  const setEdge = (edge: Edge, value: number) => {
    if (!single) return
    const source = fromBase(merged, base, value)
    setSelectedCues([])
    setRanges([{ ...single, [edge]: source }])
  }

  const pickCue = (cue: Cue, extend: boolean) => {
    const chosen = extend
      ? selectedCues.includes(cue.id) ? selectedCues.filter((id) => id !== cue.id) : [...selectedCues, cue.id]
      : [cue.id]
    setSelectedCues(chosen)
    setRanges(mergeRanges(cues.filter((item) => chosen.includes(item.id)).map(({ start, end }) => ({ start, end }))))
    const first = cues.find((item) => item.id === chosen[0])
    if (first && !extend) seek(first.start)
  }

  // Stable for CueTrack's memo; always acts on the latest selection.
  const latestPick = useRef(pickCue)
  useLayoutEffect(() => { latestPick.current = pickCue })
  const onPick = useMemo(() => (cue: Cue, extend: boolean) => latestPick.current(cue, extend), [])

  const zoomBy = (factor: number) => {
    const box = scroller.current
    const centre = box ? (box.scrollLeft + box.clientWidth / 2) / pps : 0
    const next = clamp(zoom * factor, MIN_ZOOM, MAX_ZOOM)
    setZoom(next)
    requestAnimationFrame(() => {
      if (box) box.scrollLeft = centre * (Math.max(viewWidth, 1) * next / Math.max(duration, 0.001)) - box.clientWidth / 2
    })
  }

  const stage = async () => {
    if (!ranges.length || problem) return
    const edit = toEdit(action, ranges)
    const ok = await drafts.run(async () => {
      let draft: Draft | undefined = drafts.active
      if (!draft) {
        const created = await api.createDraft(project.id, t('Timeline edit'))
        draft = created.drafts.find((item) => item.id === created.activeDraftId) ?? created.drafts[created.drafts.length - 1]
        const selected = await api.selectDraft(project.id, draft.id)
        draft = selected.drafts.find((item) => item.id === draft!.id) ?? draft
      }
      return api.editDraft(project.id, draft.id, { version: draft.version, timelineEdit: edit })
    })
    if (ok) setStaged(true)
  }

  const label = base === 'source' ? t('Source Time') : t('Preview Time')
  const previewDuration = toBase(merged, 'preview', duration)
  const shownDuration = base === 'source' ? duration : previewDuration
  const shown = (source: number) => toBase(merged, base, source)
  const ruler = useMemo(() => {
    const step = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600].find((seconds) => seconds * pps >= 70) ?? 600
    return Array.from({ length: Math.floor(duration / step) + 1 }, (_, index) => index * step)
  }, [pps, duration])

  if (duration <= 0) return null
  const removedLabel = impact && t('Preview {before} → {after}', {
    before: formatTime(impact.beforeDurationUs / US), after: formatTime(impact.afterDurationUs / US),
  })

  return (
    <section aria-label={t('Interactive timeline')} className="flex shrink-0 flex-col gap-2 border-t bg-card px-4 py-3 text-xs">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <h2 className="text-sm font-semibold">{t('Timeline')}</h2>
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          spacing={0}
          aria-label={t('Time base')}
          value={base}
          onValueChange={(option) => { if (option) setBase(option as TimeBase) }}
        >
          {(['preview', 'source'] as const).map((option) => (
            <ToggleGroupItem key={option} value={option}>
              {option === 'source' ? t('Source Time') : t('Preview Time')}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <span className="tabular-nums text-muted-foreground" aria-live="off">
          {label}: <PlayheadTime cuts={merged} base={base} /> / {formatTime(shownDuration)}
        </span>
        <div className="ml-auto flex items-center gap-1">
          <Toggle size="sm" variant="outline" aria-label={t('Loop selection')} title={t('Loop selection')}
            pressed={loop} disabled={!single} onPressedChange={setLoop}>
            <Repeat />
          </Toggle>
          <Separator orientation="vertical" className="mx-1 h-5" />
          <Button size="icon-sm" variant="ghost" aria-label={t('Zoom out')} title={t('Zoom out')} disabled={zoom <= MIN_ZOOM} onClick={() => zoomBy(0.5)}>
            <ZoomOut />
          </Button>
          <span className="w-10 text-center tabular-nums">{zoom}×</span>
          <Button size="icon-sm" variant="ghost" aria-label={t('Zoom in')} title={t('Zoom in')} disabled={zoom >= MAX_ZOOM} onClick={() => zoomBy(2)}>
            <ZoomIn />
          </Button>
        </div>
      </div>

      <div
        ref={scroller}
        tabIndex={0}
        role="group"
        aria-label={t('Waveform, Cues and cuts')}
        className="relative overflow-x-auto overflow-y-hidden rounded-lg border bg-muted/60 outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
        onKeyDown={(event) => {
          const step = event.shiftKey ? 5 : 1
          const time = player.video?.currentTime ?? 0
          if (event.key === 'ArrowRight') { seek(time + step); event.preventDefault() }
          if (event.key === 'ArrowLeft') { seek(time - step); event.preventDefault() }
        }}
      >
        <div
          className="relative cursor-crosshair touch-none select-none"
          style={{ width, height: HEIGHT + 20 }}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={() => { drag.current = null }}
        >
          <div className="absolute inset-x-0 top-0 h-5 border-b text-[10px] text-muted-foreground" aria-hidden="true">
            {ruler.map((second) => (
              <span key={second} className="absolute top-0.5 border-l pl-1 tabular-nums" style={{ left: x(second) }}>
                {formatTime(shown(second))}
              </span>
            ))}
          </div>
          <div className="absolute inset-x-0 bottom-0" style={{ height: HEIGHT }}>
            {wave && wave.hasAudio && <Wave peaks={wave.peaks} width={width} />}
            <CueTrack cues={cues} selected={selectedCues} pps={pps} onPick={onPick} />
            {merged.map((cut) => (
              <span
                key={`${cut.start}-${cut.end}`}
                role="img"
                aria-label={t('Cut {start}–{end}', { start: formatTime(cut.start), end: formatTime(cut.end) })}
                className="pointer-events-none absolute inset-y-0 border-x-2 border-destructive bg-destructive/20 bg-[repeating-linear-gradient(135deg,transparent_0_4px,color-mix(in_oklch,var(--destructive)_30%,transparent)_4px_8px)]"
                style={{ left: x(cut.start), width: Math.max(2, x(cut.end) - x(cut.start)) }}
              />
            ))}
            {ranges.map((range, index) => (
              <span
                key={index}
                className="pointer-events-none absolute inset-y-0 border-y-2 border-primary bg-primary/20"
                style={{ left: x(range.start), width: Math.max(1, x(range.end) - x(range.start)) }}
              >
                {single && (['start', 'end'] as const).map((edge) => (
                  <span
                    key={edge}
                    data-edge={edge}
                    className={`pointer-events-auto absolute inset-y-0 w-2 cursor-ew-resize bg-primary ${edge === 'start' ? '-left-1' : '-right-1'}`}
                  />
                ))}
              </span>
            ))}
            <PlayheadLine pps={pps} />
          </div>
        </div>
      </div>
      {project.video.hasAudio && !wave && !waveError && <p className="text-muted-foreground">{t('Loading waveform…')}</p>}
      {waveError && <p role="alert" className="text-destructive">{waveError}</p>}
      {!project.video.hasAudio && <p className="text-muted-foreground">{t('No waveform: this video has no audio track')}</p>}

      <div className="flex flex-wrap items-end gap-x-3 gap-y-2">
        <TimeField
          label={`${t('Start')} (${label})`}
          value={single ? shown(single.start) : 0}
          disabled={!single || locked}
          onCommit={(value) => setEdge('start', value)}
        />
        <TimeField
          label={`${t('End')} (${label})`}
          value={single ? shown(single.end) : 0}
          disabled={!single || locked}
          onCommit={(value) => setEdge('end', value)}
        />
        <SelectField
          label={t('Action')}
          className="w-52"
          value={action}
          onChange={(value) => setAction(value as Action)}
          options={[
            { value: 'remove', label: t('Remove selection') },
            { value: 'keep', label: t('Keep only selection') },
            { value: 'restore', label: t('Restore cut') },
          ]}
        />
        <Button size="sm" variant="outline" disabled={!single} onClick={() => { if (single) { seek(single.start); void player.video?.play() } }}>
          <Play />
          {t('Play selection')}
        </Button>
        <Button size="sm" variant="ghost" disabled={!ranges.length} onClick={() => { setRanges([]); setSelectedCues([]); setLoop(false) }}>
          <Eraser />
          {t('Clear selection')}
        </Button>
        {onAssistantRange && (
          <Button size="sm" variant="ghost" disabled={!single || !!problem} onClick={() => {
            if (single) onAssistantRange({
              startUs: Math.round(single.start * US), endUs: Math.round(single.end * US), timeBase: 'source',
            })
          }}><Target />{t('Use time range as scope')}</Button>
        )}
        <Button
          size="sm"
          className="ml-auto"
          disabled={locked || drafts.busy || !impact || !!problem}
          onClick={() => void stage()}
        >
          <Layers />
          {t('Stage in draft')}
        </Button>
        {staged && <span role="status" className="text-muted-foreground">{t('Staged. Review and commit it in Draft Edit Plans.')}</span>}
      </div>

      <div aria-live="polite" className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        {problem && <span role="alert" className="text-destructive">{t(PROBLEMS[problem])}</span>}
        {impactError && !problem && <span role="alert" className="text-destructive">{impactError}</span>}
        {impact && !problem && (
          <>
            <span className="tabular-nums">{removedLabel}</span>
            <span>{t('Affected Cues: {count}', { count: impact.cues.length })}</span>
            <span>{t('Hidden Cues: {count}', { count: impact.cues.filter((entry) => entry.status === 'removed').length })}</span>
            {impact.warnings.map((warning) => (
              <span key={warning} className="text-warning">
                {timelineWarnings[warning] ? t(timelineWarnings[warning]) : warning}
              </span>
            ))}
          </>
        )}
        {!ranges.length && <span className="text-muted-foreground">{t('Drag on the waveform or pick Cues to select a range. Shift-click adds Cues.')}</span>}
      </div>
    </section>
  )
}
