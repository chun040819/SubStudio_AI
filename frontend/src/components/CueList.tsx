import { type Message, useI18n } from '@/lib/i18n'
import { useEffect, useRef, useState } from 'react'
import { byStart, isNewCue, NEW_CUE_PREFIX, type Cue, type TargetLanguage } from '@/api'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import { Button } from '@/components/ui/button'
import { player, usePlayhead } from '@/lib/player'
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
  const time = usePlayhead()
  const active = cues.find((cue) => time >= cue.start && time < cue.end)?.id
  const overlaps = overlapping(cues)
  const activeRow = useRef<HTMLLIElement>(null)

  useEffect(() => {
    if (active && player.video && !player.video.paused) activeRow.current?.scrollIntoView({ block: 'nearest' })
  }, [active])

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

  return (
    <aside className="flex min-h-0 flex-col border-r text-sm">
      <div className="flex items-center justify-between border-b px-4 py-2">
        <span className="text-muted-foreground">{t(cues.length === 1 ? '{count} Cue' : '{count} Cues', { count: cues.length })}</span>
        <GlassButton size="sm" material="tinted" disabled={locked} onClick={add}>
          {t('Add at playhead')}
        </GlassButton>
      </div>
      <div className="flex gap-2 border-b px-4 py-2">
        <GlassButton size="sm" material="tinted" disabled={locked || !canUndo} onClick={undo}>{t('Undo')}</GlassButton>
        <GlassButton size="sm" material="tinted" disabled={locked || !canRedo} onClick={redo}>{t('Redo')}</GlassButton>
      </div>
      {locked && <p className="text-muted-foreground border-b p-4">{t('Locked while a Job is running.')}</p>}
      {cues.length === 0 ? (
        <p className="text-muted-foreground p-4">{t('No Cues yet.')}</p>
      ) : (
        <ol inert={locked} className={`overflow-y-auto ${locked ? 'opacity-50' : ''}`}>
          {cues.map((cue, index) => (
            <CueRow
              key={cue.id}
              ref={cue.id === active ? activeRow : undefined}
              cue={cue}
              assistantSelected={assistantSelection?.ids.includes(cue.id)}
              onAssistantToggle={assistantSelection ? () => assistantSelection.toggle(cue.id) : undefined}
              onAssistantText={assistantSelection ? (range) => assistantSelection.selectText({ ...range, cueId: cue.id }) : undefined}
              active={cue.id === active}
              overlaps={overlaps.has(cue.id)}
              targetLang={targetLang}
              onRetranslate={targetLang ? () => void translate({ target: targetLang, ids: [cue.id] }) : undefined}
              onChange={(fields) => change(cue, fields)}
              onProtect={(selection) => void protectText(cue.id, selection)}
              onUnlock={(protectionId) => void unlockText(cue.id, protectionId)}
              onSplit={round(time) > cue.start && round(time) < cue.end ? (cursor) => split(cue, cursor) : undefined}
              onMerge={index + 1 < cues.length ? () => merge(cue, cues[index + 1]) : undefined}
              onDelete={() => edit({ cues: cues.filter((other) => other.id !== cue.id) }, true)}
            />
          ))}
        </ol>
      )}
    </aside>
  )
}

type RowProps = {
  assistantSelected?: boolean
  onAssistantToggle?: () => void
  onAssistantText?: (range: { start: number; end: number; text: string }) => void
  ref?: React.Ref<HTMLLIElement>
  cue: Cue
  active: boolean
  overlaps: boolean
  targetLang: TargetLanguage | null
  onChange: (fields: Partial<Cue>) => void
  onSplit?: (cursor?: number) => void
  onMerge?: () => void
  onDelete: () => void
  onProtect: (selection: { start: number; end: number; text: string }) => void
  onUnlock: (protectionId: string) => void
  /** Absent until the Project has a target language. */
  onRetranslate?: () => void
}

function CueRow({ ref, cue, active, overlaps, targetLang, onChange, onSplit, onMerge, onDelete, onProtect, onUnlock, onRetranslate, assistantSelected, onAssistantToggle, onAssistantText }: RowProps) {
  const { t } = useI18n()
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

  return (
    <li
      ref={ref}
      onClick={seek}
      className={`flex flex-col gap-1 border-b px-4 py-2 ${active ? 'bg-accent' : ''}`}
    >
      <div className="flex items-center gap-1 text-xs tabular-nums" onClick={(event) => event.stopPropagation()}>
        {onAssistantToggle && (
          <input type="checkbox" checked={assistantSelected} onChange={onAssistantToggle} aria-label={t('Select Cue for Assistant')} />
        )}
        <TimeInput key={`s${cue.start}`} field="start" value={cue.start} onCommit={(v) => setTime('start', v)} />
        <TimeInput key={`e${cue.end}`} field="end" value={cue.end} onCommit={(v) => setTime('end', v)} />
        <Button size="sm" variant="ghost" className="ml-auto" aria-label={t('Delete Cue')} onClick={onDelete}>
          ✕
        </Button>
      </div>
      <textarea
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
        className="bg-background w-full resize-none rounded border px-2 py-1"
      />
      {range && onAssistantText && (
        <button type="button" className="self-start text-xs underline" onClick={(event) => {
          event.stopPropagation()
          onAssistantText({
            start: Array.from(cue.text.slice(0, range.start)).length,
            end: Array.from(cue.text.slice(0, range.end)).length,
            text: cue.text.slice(range.start, range.end),
          })
        }}>{t('Use selected text as scope')}</button>
      )}
      {(targetLang || cue.translation !== null) && (
        <textarea
          aria-label={t('Translation')}
          placeholder={targetLang ? t('Translation ({language})', { language: targetLang }) : t('Translation')}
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
              {t('Stale Translation: the original changed')}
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
              {t('Re-translate')}
            </Button>
          )}
        </div>
      )}
      <div className="flex flex-wrap gap-1" onClick={(event) => event.stopPropagation()}>
        <Button
          size="sm"
          variant="ghost"
          disabled={!onSplit}
          onClick={() => onSplit?.(selection.current?.text === cue.text ? selection.current?.cursor : undefined)}
        >
          {t('Split at playhead')}
        </Button>
        <Button size="sm" variant="ghost" disabled={!onMerge} onClick={onMerge}>{t('Merge with next')}</Button>
        <Button
          size="sm"
          variant="ghost"
          disabled={!range || isNewCue(cue)}
          onClick={() => range && onProtect({ ...range, text: cue.text })}
        >
          {t('Protect selection')}
        </Button>
      </div>
      {cue.protectedRanges?.map((item) => (
        <div key={item.id} className="flex items-center gap-2 text-xs" onClick={(event) => event.stopPropagation()}>
          <span className={`rounded px-1.5 py-0.5 ${item.flagged ? 'bg-amber-100 text-amber-800' : 'bg-accent'}`}
            title={item.flagged ? t('Changed ambiguously: not protected') : t('Protected text')}>
            {item.text}
          </span>
          {item.flagged && <span role="status" className="text-amber-700">{t('Changed ambiguously: not protected')}</span>}
          <Button size="sm" variant="outline" className="ml-auto" disabled={isNewCue(cue)} onClick={() => onUnlock(item.id)}>
            {t('Unlock')}
          </Button>
        </div>
      ))}
      {timeError && <p className="text-destructive text-xs">{t(timeError)}</p>}
      {overlaps && !timeError && <p className="text-xs text-amber-600">{t('Overlaps a neighbouring Cue')}</p>}
    </li>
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
    <span className="flex items-center gap-0.5">
      <input
        aria-label={t(field === 'start' ? 'Start time (seconds)' : 'End time (seconds)')}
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
        title={setToPlayhead}
        aria-label={setToPlayhead}
        onClick={() => onCommit(player.video?.currentTime ?? 0)}
      >
        ⏱
      </Button>
    </span>
  )
}
