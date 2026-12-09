import { useEffect, useRef, useState } from 'react'
import { byStart, isNewCue, NEW_CUE_PREFIX, type Cue, type TargetLanguage } from '@/api'
import { Button } from '@/components/ui/button'
import { player } from '@/lib/player'
import { useStore } from '@/store'

const DEFAULT_LENGTH = 2
let tmpCounter = 0

const round = (seconds: number) => Math.round(seconds * 1000) / 1000
const sorted = (cues: Cue[]) => [...cues].sort(byStart)

/** IDs of Cues that overlap the one before them. */
function overlapping(cues: Cue[]): Set<string> {
  const ids = new Set<string>()
  cues.forEach((cue, index) => {
    const previous = cues[index - 1]
    if (previous && cue.start < previous.end) {
      ids.add(cue.id)
      ids.add(previous.id)
    }
  })
  return ids
}

function usePlayhead(): number {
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

type ListProps = { cues: Cue[]; locked: boolean; /** Set once the Project has been translated. */ targetLang: TargetLanguage | null }

export function CueList({ cues, locked, targetLang }: ListProps) {
  const edit = useStore((s) => s.edit)
  const translate = useStore((s) => s.translate)
  const time = usePlayhead()
  const active = cues.find((cue) => time >= cue.start && time < cue.end)?.id
  const overlaps = overlapping(cues)
  const activeRow = useRef<HTMLLIElement>(null)

  useEffect(() => {
    if (active && player.video && !player.video.paused) activeRow.current?.scrollIntoView({ block: 'nearest' })
  }, [active])

  const change = (id: string, fields: Partial<Cue>) =>
    edit({ cues: sorted(cues.map((cue) => (cue.id === id ? { ...cue, ...fields } : cue))) })

  const add = () => {
    const start = round(player.video?.currentTime ?? 0)
    const cue: Cue = { id: `${NEW_CUE_PREFIX}${++tmpCounter}`, start, end: round(start + DEFAULT_LENGTH), text: '', translation: null }
    edit({ cues: sorted([...cues, cue]) })
  }

  return (
    <aside className="flex min-h-0 flex-col border-r text-sm">
      <div className="flex items-center justify-between border-b px-4 py-2">
        <span className="text-muted-foreground">{cues.length} Cues</span>
        <Button size="sm" variant="outline" disabled={locked} onClick={add}>
          + Add at playhead
        </Button>
      </div>
      {locked && <p className="text-muted-foreground border-b p-4">Locked while a Job is running.</p>}
      {cues.length === 0 ? (
        <p className="text-muted-foreground p-4">No Cues yet.</p>
      ) : (
        <ol inert={locked} className={`overflow-y-auto ${locked ? 'opacity-50' : ''}`}>
          {cues.map((cue) => (
            <CueRow
              key={cue.id}
              ref={cue.id === active ? activeRow : undefined}
              cue={cue}
              active={cue.id === active}
              overlaps={overlaps.has(cue.id)}
              targetLang={targetLang}
              onRetranslate={targetLang ? () => void translate({ target: targetLang, ids: [cue.id] }) : undefined}
              onChange={(fields) => change(cue.id, fields)}
              onDelete={() => edit({ cues: cues.filter((other) => other.id !== cue.id) })}
            />
          ))}
        </ol>
      )}
    </aside>
  )
}

type RowProps = {
  ref?: React.Ref<HTMLLIElement>
  cue: Cue
  active: boolean
  overlaps: boolean
  targetLang: TargetLanguage | null
  onChange: (fields: Partial<Cue>) => void
  onDelete: () => void
  /** Absent until the Project has a target language. */
  onRetranslate?: () => void
}

function CueRow({ ref, cue, active, overlaps, targetLang, onChange, onDelete, onRetranslate }: RowProps) {
  const translation = cue.translation ?? ''
  const [timeError, setTimeError] = useState<string | null>(null)

  const setTime = (field: 'start' | 'end', value: number) => {
    if (!Number.isFinite(value) || value < 0) return setTimeError('Times must be 0 or more')
    const next = { ...cue, [field]: round(value) }
    if (next.start >= next.end) return setTimeError('Start must be before end')
    setTimeError(null)
    onChange({ [field]: round(value) })
  }

  const seek = () => {
    if (player.video) player.video.currentTime = cue.start
  }

  return (
    <li
      ref={ref}
      onClick={seek}
      className={`flex flex-col gap-1 border-b px-4 py-2 ${active ? 'bg-accent' : ''}`}
    >
      <div className="flex items-center gap-1 text-xs tabular-nums" onClick={(event) => event.stopPropagation()}>
        <TimeInput key={`s${cue.start}`} label="Start" value={cue.start} onCommit={(v) => setTime('start', v)} />
        <TimeInput key={`e${cue.end}`} label="End" value={cue.end} onCommit={(v) => setTime('end', v)} />
        <Button size="sm" variant="ghost" className="ml-auto" aria-label="Delete Cue" onClick={onDelete}>
          ✕
        </Button>
      </div>
      <textarea
        aria-label="Cue text"
        value={cue.text}
        rows={Math.max(1, cue.text.split('\n').length)}
        onChange={(event) => onChange({ text: event.target.value })}
        onFocus={seek}
        className="bg-background w-full resize-none rounded border px-2 py-1"
      />
      {(targetLang || cue.translation !== null) && (
        <textarea
          aria-label="Translation"
          placeholder={targetLang ? `Translation (${targetLang})` : 'Translation'}
          value={translation}
          rows={Math.max(1, translation.split('\n').length)}
          // Marked as edited by hand on save; an emptied box removes the Translation.
          onChange={(event) => onChange({ translation: event.target.value || null })}
          onFocus={seek}
          className="bg-background w-full resize-none rounded border px-2 py-1 text-amber-700 dark:text-amber-300"
        />
      )}
      {(cue.translationStale || (onRetranslate && cue.translation === null && cue.text.trim())) && (
        <div className="flex items-center gap-2 text-xs" onClick={(event) => event.stopPropagation()}>
          {cue.translationStale && (
            <span role="status" className="rounded bg-amber-100 px-1.5 py-0.5 text-amber-800">
              Stale Translation: the original changed
            </span>
          )}
          {onRetranslate && (
            <Button
              size="sm"
              variant="outline"
              className="ml-auto"
              // A Cue the server has not given an ID yet cannot be asked for.
              disabled={isNewCue(cue)}
              onClick={onRetranslate}
            >
              Re-translate
            </Button>
          )}
        </div>
      )}
      {timeError && <p className="text-destructive text-xs">{timeError}</p>}
      {overlaps && !timeError && <p className="text-xs text-amber-600">Overlaps a neighbouring Cue</p>}
    </li>
  )
}

function TimeInput({ label, value, onCommit }: { label: string; value: number; onCommit: (seconds: number) => void }) {
  const [draft, setDraft] = useState(String(value))
  const commit = () => {
    const seconds = Number(draft)
    if (seconds !== value) onCommit(seconds)
    setDraft(String(value))
  }
  return (
    <span className="flex items-center gap-0.5">
      <input
        aria-label={`${label} (seconds)`}
        type="number"
        step="0.1"
        min="0"
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => event.key === 'Enter' && commit()}
        className="bg-background w-16 rounded border px-1 py-0.5"
      />
      <Button
        size="sm"
        variant="ghost"
        title={`Set ${label.toLowerCase()} to current time`}
        aria-label={`Set ${label.toLowerCase()} to current time`}
        onClick={() => onCommit(player.video?.currentTime ?? 0)}
      >
        ⏱
      </Button>
    </span>
  )
}
