import { type Message, useI18n } from '@/lib/i18n'
import { CheckField, TextField } from '@/components/fields'
import { memo, useDeferredValue, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Lock, LockOpen, Merge, MoreHorizontal, Plus, Redo2, RefreshCw, Scissors, Search, Timer, Trash2, Undo2 } from 'lucide-react'
import { byStart, isNewCue, NEW_CUE_PREFIX, type Cue, type TargetLanguage } from '@/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { Textarea } from '@/components/ui/textarea'
import { formatTime } from '@/lib/format'
import { cn } from '@/lib/utils'
import { player, usePlayheadValue } from '@/lib/player'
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

const newCueId = () => `${NEW_CUE_PREFIX}${++tmpCounter}`

function splitText(text: string, ratio: number, cursor?: number): [string, string] {
  const graphemes = Array.from(new Intl.Segmenter().segment(text), ({ index }) => index)
  const inside = (index: number) => index > 0 && index < text.length
  const words = Array.from(new Intl.Segmenter(undefined, { granularity: 'word' }).segment(text), ({ index }) => index)
  const boundaries = (cursor === undefined ? words : graphemes).filter(inside)
  const preferred = cursor ?? text.length * ratio
  const candidates = boundaries.length ? boundaries : graphemes.filter(inside)
  const cut = candidates.reduce((best, index) =>
    Math.abs(index - preferred) < Math.abs(best - preferred) ? index : best,
  candidates[0] ?? (ratio < 0.5 ? 0 : text.length))
  return [text.slice(0, cut).trimEnd(), text.slice(cut).trimStart()]
}

function joinText(left: string, right: string, language: string | null) {
  const first = left.trimEnd()
  const second = right.trimStart()
  if (!first || !second) return first || second
  const joinsWithoutSpaces = language
    ? /^(zh|ja)(-|$)/.test(language)
    : /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}]/u.test(first + second)
  return first + (joinsWithoutSpaces ? '' : ' ') + second
}

type ListProps = {
  assistantSelection?: {
    ids: string[]
    toggle: (id: string) => void
    selectText: (range: { cueId: string; start: number; end: number; text: string }) => void
  }
  cues: Cue[]
  locked: boolean
  sourceLang: string | null
  /** Set once the Project has been translated. */
  targetLang: TargetLanguage | null
}

export function CueList({ cues, locked, sourceLang, targetLang, assistantSelection }: ListProps) {
  const { t } = useI18n()
  const edit = useStore((s) => s.edit)
  const undo = useStore((s) => s.undo)
  const redo = useStore((s) => s.redo)
  const canUndo = useStore((s) => !!s.current?.canUndo || s.saveState === 'saving')
  const canRedo = useStore((s) => !!s.current?.canRedo && s.saveState === 'saved')
  const translate = useStore((s) => s.translate)
  const protectText = useStore((s) => s.protectText)
  const unlockText = useStore((s) => s.unlockText)
  // Read every frame, but the list re-renders only when the active or splittable Cue changes.
  const active = usePlayheadValue((time) => cues.find((cue) => time >= cue.start && time < cue.end)?.id)
  const splittable = usePlayheadValue((time) => {
    const at = round(time)
    return cues.filter((cue) => at > cue.start && at < cue.end).map((cue) => cue.id).join('\n')
  })
  const splittableIds = useMemo(() => new Set(splittable.split('\n')), [splittable])
  const overlaps = useMemo(() => overlapping(cues), [cues])
  const assistantIds = useMemo(() => new Set(assistantSelection?.ids), [assistantSelection?.ids])
  const activeRow = useRef<HTMLLIElement>(null)

  useEffect(() => {
    if (active && player.video && !player.video.paused) activeRow.current?.scrollIntoView({ block: 'nearest' })
  }, [active])

  const byId = (id: string) => cues.find((cue) => cue.id === id)

  const change = (cue: Cue, fields: Partial<Cue>) => {
    if (Object.entries(fields).every(([key, value]) => cue[key as keyof Cue] === value)) return
    const next = { ...cue, ...fields }
    next.translationStale = !!next.translation && (!!cue.translationStale || cue.text !== next.text)
    next.translationEdited = !!next.translation && (!!cue.translationEdited || cue.translation !== next.translation)
    edit({ cues: sorted(cues.map((other) => other.id === cue.id ? next : other)) },
      fields.start !== undefined || fields.end !== undefined)
  }

  const add = () => {
    const start = round(player.video?.currentTime ?? 0)
    const cue: Cue = { id: newCueId(), start, end: round(start + DEFAULT_LENGTH), text: '', translation: null }
    edit({ cues: sorted([...cues, cue]) }, true)
  }

  const split = (cue: Cue, cursor?: number) => {
    const cut = round(player.video?.currentTime ?? 0)
    if (cut <= cue.start || cut >= cue.end) return
    const ratio = (cut - cue.start) / (cue.end - cue.start)
    const text = splitText(cue.text, ratio, cursor)
    const translations = splitText(cue.translation ?? '', ratio)
    const [left, right] = text.map((part, index): Cue => ({
      id: newCueId(),
      start: index === 0 ? cue.start : cut,
      end: index === 0 ? cut : cue.end,
      text: part,
      translation: translations[index] || null,
      translationStale: !!translations[index],
      translationEdited: !!translations[index] && !!cue.translationEdited,
    }))
    edit({ cues: sorted(cues.flatMap((other) => other.id === cue.id ? [left, right] : [other])) })
  }

  const merge = (cue: Cue, next: Cue) => {
    const translation = joinText(cue.translation ?? '', next.translation ?? '', targetLang) || null
    const merged = {
      ...cue,
      end: Math.max(cue.end, next.end),
      text: joinText(cue.text, next.text, sourceLang),
      translation,
      translationStale: !!translation,
      translationEdited: !!cue.translationEdited || !!next.translationEdited,
    }
    edit({ cues: cues.filter((other) => other.id !== next.id).map((other) => other.id === cue.id ? merged : other) }, true)
  }

  // Rows are memoized, so they get one stable set of actions that always act on the latest Cues.
  const handlers = {
    change: (id: string, fields: Partial<Cue>) => { const cue = byId(id); if (cue) change(cue, fields) },
    split: (id: string, cursor?: number) => { const cue = byId(id); if (cue) split(cue, cursor) },
    merge: (id: string) => {
      const index = cues.findIndex((cue) => cue.id === id)
      if (index >= 0 && index + 1 < cues.length) merge(cues[index], cues[index + 1])
    },
    remove: (id: string) => edit({ cues: cues.filter((other) => other.id !== id) }, true),
    protect: (id: string, selection: { start: number; end: number; text: string }) => void protectText(id, selection),
    unlock: (id: string, protectionId: string) => void unlockText(id, protectionId),
    retranslate: (id: string) => { if (targetLang) void translate({ target: targetLang, ids: [id] }) },
    assistantToggle: (id: string) => assistantSelection?.toggle(id),
    assistantText: (id: string, range: { start: number; end: number; text: string }) =>
      assistantSelection?.selectText({ ...range, cueId: id }),
  }
  const latest = useRef(handlers)
  useLayoutEffect(() => {
    latest.current = handlers
  })
  const actions = useMemo<RowActions>(() => ({
    change: (id, fields) => latest.current.change(id, fields),
    split: (id, cursor) => latest.current.split(id, cursor),
    merge: (id) => latest.current.merge(id),
    remove: (id) => latest.current.remove(id),
    protect: (id, selection) => latest.current.protect(id, selection),
    unlock: (id, protectionId) => latest.current.unlock(id, protectionId),
    retranslate: (id) => latest.current.retranslate(id),
    assistantToggle: (id) => latest.current.assistantToggle(id),
    assistantText: (id, range) => latest.current.assistantText(id, range),
  }), [])

  const [query, setQuery] = useState('')
  const search = useDeferredValue(query.trim().toLocaleLowerCase())
  const shown = useMemo(() => search
    ? cues.filter((cue) => cue.text.toLocaleLowerCase().includes(search) || !!cue.translation?.toLocaleLowerCase().includes(search))
    : cues, [cues, search])
  const indexOf = useMemo(() => new Map(cues.map((cue, index) => [cue.id, index])), [cues])

  return (
    <aside className="bg-card flex min-h-0 flex-col border-r text-sm max-lg:max-h-[70dvh]">
      <div className="flex items-center gap-1 border-b px-3 py-2">
        <h2 className="font-semibold">{t('Subtitles')}</h2>
        <Badge variant="secondary" className="tabular-nums">{cues.length}</Badge>
        <span className="sr-only">{t(cues.length === 1 ? '{count} Cue' : '{count} Cues', { count: cues.length })}</span>
        <div className="ml-auto flex items-center gap-0.5">
          <Button variant="ghost" size="icon-sm" aria-label={t('Undo')} title={t('Undo')} disabled={locked || !canUndo} onClick={undo}><Undo2 /></Button>
          <Button variant="ghost" size="icon-sm" aria-label={t('Redo')} title={t('Redo')} disabled={locked || !canRedo} onClick={redo}><Redo2 /></Button>
          <Button size="sm" disabled={locked} onClick={add}>
            <Plus data-icon="inline-start" />
            {t('Add at playhead')}
          </Button>
        </div>
      </div>
      {cues.length > 0 && (
        <div className="relative border-b px-3 py-2">
          <Search aria-hidden className="text-muted-foreground pointer-events-none absolute top-1/2 left-5 size-3.5 -translate-y-1/2" />
          <TextField type="search" aria-label={t('Search Cues')} placeholder={t('Search Cues')} value={query}
            onValueChange={setQuery} className="h-8 pl-7" />
        </div>
      )}
      {locked && <p className="bg-muted text-muted-foreground border-b px-3 py-2 text-xs">{t('Locked while a Job is running.')}</p>}
      {cues.length === 0 ? (
        <Empty className="flex-none">
          <EmptyHeader>
            <EmptyTitle>{t('No Cues yet.')}</EmptyTitle>
            <EmptyDescription>{t('Generate Cues')}</EmptyDescription>
          </EmptyHeader>
        </Empty>
      ) : shown.length === 0 ? (
        <p className="text-muted-foreground p-4 text-center">{t('No Cues match "{query}".', { query: query.trim() })}</p>
      ) : (
        <ol inert={locked} className={cn('min-h-0 flex-1 overflow-y-auto', locked && 'opacity-50')}>
          {shown.map((cue) => {
            const index = indexOf.get(cue.id) ?? 0
            return (
              <CueRow
                key={cue.id}
                ref={cue.id === active ? activeRow : undefined}
                cue={cue}
                index={index}
                assistant={!!assistantSelection}
                assistantSelected={assistantIds.has(cue.id)}
                active={cue.id === active}
                overlaps={overlaps.has(cue.id)}
                targetLang={targetLang}
                canSplit={splittableIds.has(cue.id)}
                canMerge={index + 1 < cues.length}
                actions={actions}
              />
            )
          })}
        </ol>
      )}
    </aside>
  )
}

type TextRange = { start: number; end: number; text: string }

/** What a row can do to its Cue, by ID. Stable for the list's lifetime so rows can skip re-rendering. */
type RowActions = {
  change: (id: string, fields: Partial<Cue>) => void
  split: (id: string, cursor?: number) => void
  merge: (id: string) => void
  remove: (id: string) => void
  protect: (id: string, selection: TextRange) => void
  unlock: (id: string, protectionId: string) => void
  retranslate: (id: string) => void
  assistantToggle: (id: string) => void
  assistantText: (id: string, range: TextRange) => void
}

type RowProps = {
  /** Set while the Assistant panel is open. */
  assistant: boolean
  assistantSelected: boolean
  ref?: React.Ref<HTMLLIElement>
  cue: Cue
  /** Position in the whole list, shown as the Cue number. */
  index: number
  active: boolean
  overlaps: boolean
  /** Absent until the Project has a target language; then the Cue can be re-translated. */
  targetLang: TargetLanguage | null
  canSplit: boolean
  canMerge: boolean
  actions: RowActions
}

const CueRow = memo(function CueRow({ ref, cue, index, active, overlaps, targetLang, canSplit, canMerge, actions, assistant, assistantSelected }: RowProps) {
  const { t } = useI18n()
  const id = cue.id
  const onChange = (fields: Partial<Cue>) => actions.change(id, fields)
  const onSplit = canSplit ? (cursor?: number) => actions.split(id, cursor) : undefined
  const onMerge = canMerge ? () => actions.merge(id) : undefined
  const onDelete = () => actions.remove(id)
  const onProtect = (selection: TextRange) => actions.protect(id, selection)
  const onUnlock = (protectionId: string) => actions.unlock(id, protectionId)
  const onRetranslate = targetLang ? () => actions.retranslate(id) : undefined
  const onAssistantToggle = assistant ? () => actions.assistantToggle(id) : undefined
  const onAssistantText = assistant ? (range: TextRange) => actions.assistantText(id, range) : undefined
  const translation = cue.translation ?? ''
  const selection = useRef<{ text: string; cursor: number } | null>(null)
  // UTF-16 offsets as the browser reports them; the server widens them to whole graphemes.
  const [range, setRange] = useState<{ start: number; end: number } | null>(null)
  const [timeError, setTimeError] = useState<Message | null>(null)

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

  const stop = (event: React.SyntheticEvent) => event.stopPropagation()
  const canProtect = !!range && !isNewCue(cue)

  return (
    <li
      ref={ref}
      onClick={seek}
      aria-current={active || undefined}
      className={cn('defer-row group/cue relative flex flex-col gap-1.5 border-b px-3 py-2.5 motion-safe:transition-colors',
        active ? 'bg-accent/70 before:bg-primary before:absolute before:inset-y-0 before:left-0 before:w-0.5' : 'hover:bg-muted/50')}
    >
      <div className="flex items-center gap-1 text-xs tabular-nums" onClick={stop}>
        {onAssistantToggle && (
          <CheckField hideLabel checked={!!assistantSelected} onChange={() => onAssistantToggle()} label={t('Select Cue for Assistant')} />
        )}
        <span className="text-muted-foreground w-7 shrink-0 font-medium">#{index + 1}</span>
        <TimeInput key={`s${cue.start}`} field="start" value={cue.start} onCommit={(v) => setTime('start', v)} />
        <span aria-hidden className="text-muted-foreground">–</span>
        <TimeInput key={`e${cue.end}`} field="end" value={cue.end} onCommit={(v) => setTime('end', v)} />
        <div className="ml-auto flex items-center">
          <Button variant="ghost" size="icon-xs" aria-label={t('Split at playhead')} title={t('Split at playhead')} disabled={!onSplit}
            onClick={() => onSplit?.(selection.current?.text === cue.text ? selection.current?.cursor : undefined)}>
            <Scissors />
          </Button>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="ghost" size="icon-xs" aria-label={t('More Cue actions')} title={t('More Cue actions')}><MoreHorizontal /></Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" onClick={stop}>
              <DropdownMenuItem disabled={!onMerge} onSelect={() => onMerge?.()}><Merge />{t('Merge with next')}</DropdownMenuItem>
              <DropdownMenuItem disabled={!canProtect} onSelect={() => range && onProtect({ ...range, text: cue.text })}><Lock />{t('Protect selection')}</DropdownMenuItem>
              {onRetranslate && (
                // A Cue the server has not given an ID yet cannot be asked for.
                <DropdownMenuItem disabled={isNewCue(cue)} onSelect={onRetranslate}><RefreshCw />{t('Re-translate')}</DropdownMenuItem>
              )}
              <DropdownMenuSeparator />
              <DropdownMenuItem variant="destructive" onSelect={onDelete}><Trash2 />{t('Delete Cue')}</DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>
      <Textarea
        aria-label={t('Cue text')}
        value={cue.text}
        rows={Math.max(1, cue.text.split('\n').length)}
        onChange={(event) => onChange({ text: event.target.value })}
        onFocus={seek}
        onSelect={(event) => {
          const { selectionStart, selectionEnd, value } = event.currentTarget
          setRange(selectionEnd > selectionStart ? { start: selectionStart, end: selectionEnd } : null)
          selection.current = selectionStart > 0 && selectionStart < value.length
            ? { text: value, cursor: selectionStart }
            : null
        }}
        className="bg-background min-h-0 resize-none px-2 py-1.5"
      />
      {range && onAssistantText && (
        <Button variant="outline" size="xs" className="self-start" onClick={(event) => {
          event.stopPropagation()
          onAssistantText({
            start: Array.from(cue.text.slice(0, range.start)).length,
            end: Array.from(cue.text.slice(0, range.end)).length,
            text: cue.text.slice(range.start, range.end),
          })
        }}>{t('Use selected text as scope')}</Button>
      )}
      {(targetLang || cue.translation !== null) && (
        <Textarea
          aria-label={t('Translation')}
          placeholder={targetLang ? t('Translation ({language})', { language: targetLang }) : t('Translation')}
          value={translation}
          rows={Math.max(1, translation.split('\n').length)}
          // Marked as edited by hand on save; an emptied box removes the Translation.
          onChange={(event) => onChange({ translation: event.target.value || null })}
          onFocus={seek}
          className="bg-background text-info min-h-0 resize-none px-2 py-1.5"
        />
      )}
      {(cue.translationStale || (onRetranslate && cue.translation === null && cue.text.trim())) && (
        <div className="flex items-center gap-2 text-xs" onClick={stop}>
          {cue.translationStale && (
            <Badge role="status" variant="outline" className="border-warning/40 text-warning">
              {t('Stale Translation: the original changed')}
            </Badge>
          )}
          {onRetranslate && (
            <Button variant="ghost" size="xs" className="ml-auto" disabled={isNewCue(cue)} onClick={onRetranslate}>
              <RefreshCw data-icon="inline-start" />
              {t('Re-translate')}
            </Button>
          )}
        </div>
      )}
      {cue.protectedRanges?.map((item) => (
        <div key={item.id} className="flex items-center gap-2 text-xs" onClick={stop}>
          <Badge variant="outline" className={cn(item.flagged && 'border-warning/40 text-warning')}
            title={item.flagged ? t('Changed ambiguously: not protected') : t('Protected text')}>
            <Lock />
            {item.text}
          </Badge>
          {item.flagged && <span role="status" className="text-warning">{t('Changed ambiguously: not protected')}</span>}
          <Button variant="ghost" size="xs" className="ml-auto" disabled={isNewCue(cue)} onClick={() => onUnlock(item.id)}>
            <LockOpen data-icon="inline-start" />
            {t('Unlock')}
          </Button>
        </div>
      ))}
      {timeError && <p className="text-destructive text-xs">{t(timeError)}</p>}
      {overlaps && !timeError && <p className="text-warning text-xs">{t('Overlaps a neighbouring Cue')}</p>}
    </li>
  )
})

function TimeInput({ field, value, onCommit }: { field: 'start' | 'end'; value: number; onCommit: (seconds: number) => void }) {
  const { t } = useI18n()
  const setToPlayhead = t(field === 'start' ? 'Set start to current time' : 'Set end to current time')
  const [draft, setDraft] = useState(String(value))
  const commit = () => {
    const seconds = Number(draft)
    if (seconds !== value) onCommit(seconds)
    setDraft(String(value))
  }
  return (
    <span className="flex items-center">
      <TextField
        aria-label={t(field === 'start' ? 'Start time (seconds)' : 'End time (seconds)')}
        title={formatTime(value)}
        type="number"
        step="0.1"
        min="0"
        value={draft}
        onValueChange={(value) => setDraft(value)}
        onBlur={commit}
        onKeyDown={(event) => event.key === 'Enter' && commit()}
        className="h-7 w-[4.75rem] px-1.5 text-xs md:text-xs"
      />
      <Button variant="ghost" size="icon-xs" title={setToPlayhead} aria-label={setToPlayhead}
        onClick={() => onCommit(player.video?.currentTime ?? 0)}>
        <Timer />
      </Button>
    </span>
  )
}
