import { Plus, Timer, Trash2 } from 'lucide-react'
import { type Message, useI18n } from '@/lib/i18n'
import { formatTime } from '@/lib/format'
import { CheckField, TextField } from '@/components/fields'
import { memo, useDeferredValue, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { byStart, isNewCue, NEW_CUE_PREFIX, type Cue, type TargetLanguage } from '@/api'
import { AppButton, IconButton } from '@/components/AppButton'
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
  /** Shown when there are no Cues, e.g. the button that generates them. */
  empty?: ReactNode
  locked: boolean
  sourceLang: string | null
  /** Set once the Project has been translated. */
  targetLang: TargetLanguage | null
}

/** Every Cue as readable text; the chosen one opens into an editor, so a long list holds one set of controls. */
export function CueList({ cues, locked, sourceLang, targetLang, assistantSelection, empty }: ListProps) {
  const { t } = useI18n()
  const edit = useStore((s) => s.edit)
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
  const [chosen, setChosen] = useState<Pick<Cue, 'id' | 'start' | 'end'> | null>(null)
  // The server replaces the temporary ID of a new Cue; its times still identify it.
  const editing = chosen && (cues.find((cue) => cue.id === chosen.id)
    ?? (chosen.id.startsWith(NEW_CUE_PREFIX) ? cues.find((cue) => cue.start === chosen.start && cue.end === chosen.end) : undefined))?.id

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
    setChosen(cue)
    // An empty Cue matches no search.
    setQuery('')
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
    setChosen(left)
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
    choose: (id: string | null) => {
      const cue = id === null ? undefined : byId(id)
      setChosen(cue ?? null)
      if (cue && player.video) player.video.currentTime = cue.start
    },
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
    choose: (id) => latest.current.choose(id),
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
  // The Cue being edited stays, so typing cannot make its editor vanish.
  const shown = useMemo(() => search
    ? cues.filter((cue) => cue.id === editing || cue.text.toLocaleLowerCase().includes(search)
      || cue.translation?.toLocaleLowerCase().includes(search))
    : cues, [cues, search, editing])
  const lastId = cues.at(-1)?.id

  return (
    <>
      <header className="flex items-center gap-2">
        <h1 className="ap-large-title flex-1">{t('Cues')}</h1>
        <span className="text-muted-foreground text-sm">{t(cues.length === 1 ? '{count} Cue' : '{count} Cues', { count: cues.length })}</span>
        <IconButton label={t('Add at playhead')} disabled={locked} onClick={add}><Plus className="ap-icon" /></IconButton>
      </header>
      {cues.length > 0 && (
        <TextField type="search" aria-label={t('Search Cues')} placeholder={t('Search Cues')} value={query}
          onValueChange={setQuery} className="ap-search" />
      )}
      {locked && <p role="status" className="ap-footnote">{t('Locked while a Job is running.')}</p>}
      {cues.length === 0 ? (
        <div className="ap-group ap-form text-center">
          <p className="text-muted-foreground text-sm">{t('No Cues yet.')}</p>
          {empty}
        </div>
      ) : shown.length === 0 ? (
        <p role="status" className="text-muted-foreground p-4 text-center text-sm">{t('No Cues match "{query}".', { query: query.trim() })}</p>
      ) : (
        <ol inert={locked} className={`ap-group ${locked ? 'opacity-50' : ''}`}>
          {shown.map((cue) => (
            <CueRow
              key={cue.id}
              ref={cue.id === active ? activeRow : undefined}
              cue={cue}
              editing={cue.id === editing}
              assistant={!!assistantSelection}
              assistantSelected={assistantIds.has(cue.id)}
              active={cue.id === active}
              overlaps={overlaps.has(cue.id)}
              targetLang={targetLang}
              canSplit={splittableIds.has(cue.id)}
              canMerge={cue.id !== lastId}
              actions={actions}
            />
          ))}
        </ol>
      )}
    </>
  )
}

type TextRange = { start: number; end: number; text: string }

/** What a row can do to its Cue, by ID. Stable for the list's lifetime so rows can skip re-rendering. */
type RowActions = {
  /** Open a Cue for editing and seek to it; null closes the editor. */
  choose: (id: string | null) => void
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
  /** Set while the Assistant is open. */
  assistant: boolean
  assistantSelected: boolean
  ref?: React.Ref<HTMLLIElement>
  cue: Cue
  active: boolean
  editing: boolean
  overlaps: boolean
  /** Absent until the Project has a target language; then the Cue can be re-translated. */
  targetLang: TargetLanguage | null
  canSplit: boolean
  canMerge: boolean
  actions: RowActions
}

const CueRow = memo(function CueRow(props: RowProps) {
  const { t } = useI18n()
  const { ref, cue, active, editing, overlaps, assistant, assistantSelected, actions } = props
  const opener = useRef<HTMLButtonElement>(null)
  const wasEditing = useRef(editing)
  useEffect(() => {
    // Return focus to the row when its editor closes with the keyboard.
    if (wasEditing.current && !editing && document.activeElement === document.body) opener.current?.focus({ preventScroll: true })
    wasEditing.current = editing
  }, [editing])
  return (
    <li ref={ref} data-active={active || undefined} className="ap-cue flex items-start">
      {assistant && (
        <span className="py-1 pl-4">
          <CheckField hideLabel checked={assistantSelected} onChange={() => actions.assistantToggle(cue.id)} label={t('Select Cue for Assistant')} />
        </span>
      )}
      {editing ? <CueEditor {...props} /> : (
        <button ref={opener} type="button" className="ap-cue-main" aria-expanded={false} onClick={() => actions.choose(cue.id)}>
          <span className="text-muted-foreground text-xs tabular-nums">{formatTime(cue.start)} – {formatTime(cue.end)}</span>
          <span className="text-sm whitespace-pre-line">{cue.text || <span className="text-muted-foreground">{t('Empty Cue')}</span>}</span>
          {cue.translation && <span className="text-muted-foreground text-sm whitespace-pre-line">{cue.translation}</span>}
          {cue.translationStale && <span className="text-warning text-xs">{t('Stale Translation: the original changed')}</span>}
          {overlaps && <span className="text-warning text-xs">{t('Overlaps a neighbouring Cue')}</span>}
        </button>
      )}
    </li>
  )
})

/** Everything that can be done to one Cue. */
function CueEditor({ cue, overlaps, targetLang, canSplit, canMerge, actions, assistant }: RowProps) {
  const { t } = useI18n()
  const id = cue.id
  const onChange = (fields: Partial<Cue>) => actions.change(id, fields)
  const onSplit = canSplit ? (cursor?: number) => actions.split(id, cursor) : undefined
  const onMerge = canMerge ? () => actions.merge(id) : undefined
  const onDelete = () => actions.remove(id)
  const onProtect = (selection: TextRange) => actions.protect(id, selection)
  const onUnlock = (protectionId: string) => actions.unlock(id, protectionId)
  const onRetranslate = targetLang ? () => actions.retranslate(id) : undefined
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

  const textarea = useRef<HTMLTextAreaElement>(null)
  useEffect(() => { textarea.current?.focus({ preventScroll: true }) }, [])

  return (
    <div className="grid min-w-0 flex-1 gap-2 p-4 text-sm"
      onKeyDown={(event) => { if (event.key === 'Escape' && !event.nativeEvent.isComposing) actions.choose(null) }}>
      <div className="flex flex-wrap gap-2">
        <TimeInput key={`s${cue.start}`} field="start" value={cue.start} onCommit={(v) => setTime('start', v)} />
        <TimeInput key={`e${cue.end}`} field="end" value={cue.end} onCommit={(v) => setTime('end', v)} />
      </div>
      {timeError && <p role="alert" className="text-destructive text-xs">{t(timeError)}</p>}
      {overlaps && !timeError && <p className="text-warning text-xs">{t('Overlaps a neighbouring Cue')}</p>}
      <textarea
        ref={textarea}
        aria-label={t('Cue text')}
        value={cue.text}
        rows={Math.max(2, cue.text.split('\n').length)}
        onChange={(event) => onChange({ text: event.target.value })}
        onSelect={(event) => {
          const { selectionStart, selectionEnd, value } = event.currentTarget
          setRange(selectionEnd > selectionStart ? { start: selectionStart, end: selectionEnd } : null)
          selection.current = selectionStart > 0 && selectionStart < value.length
            ? { text: value, cursor: selectionStart }
            : null
        }}
        className="ap-input"
      />
      {range && onAssistantText && (
        <AppButton className="justify-self-start" onClick={() => onAssistantText({
          start: Array.from(cue.text.slice(0, range.start)).length,
          end: Array.from(cue.text.slice(0, range.end)).length,
          text: cue.text.slice(range.start, range.end),
        })}>{t('Use selected text as scope')}</AppButton>
      )}
      {(targetLang || cue.translation !== null) && (
        <textarea
          aria-label={t('Translation')}
          placeholder={targetLang ? t('Translation ({language})', { language: targetLang }) : t('Translation')}
          value={translation}
          rows={Math.max(2, translation.split('\n').length)}
          // Marked as edited by hand on save; an emptied box removes the Translation.
          onChange={(event) => onChange({ translation: event.target.value || null })}
          className="ap-input"
        />
      )}
      {cue.translationStale && <p role="status" className="text-warning text-xs">{t('Stale Translation: the original changed')}</p>}
      {cue.protectedRanges?.map((item) => (
        <div key={item.id} className="flex items-center gap-2 text-xs">
          <span className="min-w-0 flex-1 break-words">
            {t('Protected text')}: {item.text}
            {item.flagged && <span role="status" className="text-warning block">{t('Changed ambiguously: not protected')}</span>}
          </span>
          <AppButton disabled={isNewCue(cue)} onClick={() => onUnlock(item.id)}>{t('Unlock')}</AppButton>
        </div>
      ))}
      <div className="flex flex-wrap gap-2">
        <AppButton
          disabled={!onSplit}
          onClick={() => onSplit?.(selection.current?.text === cue.text ? selection.current?.cursor : undefined)}
        >
          {t('Split at playhead')}
        </AppButton>
        <AppButton disabled={!onMerge} onClick={onMerge}>{t('Merge with next')}</AppButton>
        <AppButton disabled={!range || isNewCue(cue)} onClick={() => range && onProtect({ ...range, text: cue.text })}>
          {t('Protect selection')}
        </AppButton>
        {onRetranslate && (cue.translationStale || (cue.translation === null && cue.text.trim())) && (
          // A Cue the server has not given an ID yet cannot be asked for.
          <AppButton disabled={isNewCue(cue)} onClick={onRetranslate}>{t('Re-translate')}</AppButton>
        )}
      </div>
      <div className="flex items-center justify-between gap-2">
        <IconButton label={t('Delete Cue')} variant="destructive" onClick={onDelete}><Trash2 className="ap-icon" /></IconButton>
        <AppButton onClick={() => actions.choose(null)}>{t('Finish editing')}</AppButton>
      </div>
    </div>
  )
}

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
    <span className="flex min-w-32 flex-1 items-center gap-1">
      <TextField
        aria-label={t(field === 'start' ? 'Start time (seconds)' : 'End time (seconds)')}
        type="number"
        step="0.1"
        min="0"
        value={draft}
        onValueChange={(value) => setDraft(value)}
        onBlur={commit}
        onKeyDown={(event) => event.key === 'Enter' && commit()}
        className="min-w-0 tabular-nums"
      />
      <IconButton label={setToPlayhead} onClick={() => onCommit(player.video?.currentTime ?? 0)}><Timer className="ap-icon" /></IconButton>
    </span>
  )
}
