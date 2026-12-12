import { useState } from 'react'
import { api, type CutInterval, type Draft, type DraftPreview, type Project } from '@/api'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import type { useDrafts } from '@/lib/drafts'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

type CutInput = Record<keyof CutInterval, string>

const FIELD = 'w-full rounded-md border bg-background px-2 py-1.5'

export function DraftPanel({
  project, drafts, locked, preview, setPreview,
}: {
  project: Project
  drafts: ReturnType<typeof useDrafts>
  locked: boolean
  preview: DraftPreview | null
  setPreview: (preview: DraftPreview | null) => void
}) {
  const { t } = useI18n()
  const { id, revisionId } = project
  const { state, active, busy, error, run } = drafts
  const [newName, setNewName] = useState('')
  const refresh = useStore((s) => s.refresh)
  const saveState = useStore((s) => s.saveState)
  const disabled = locked || busy || !state
  const add = async (source?: Draft) => {
    const name = newName.trim()
    if (!name) return
    const saved = await run(() => source ? api.duplicateDraft(id, source.id, name) : api.createDraft(id, name))
    if (saved) {
      setNewName('')
      setPreview(null)
    }
  }

  return (
    <section aria-label={t('Draft Edit Plans')} className="flex flex-col gap-3 text-sm">
      <h2 className="font-medium">{t('Draft Edit Plans')}</h2>
      <label className="grid gap-1">
        {t('Active Draft')}
        <select className={FIELD} value={active?.id ?? ''} disabled={disabled}
          onChange={(event) => {
            const draftId = event.target.value || null
            setPreview(null)
            void run(() => api.selectDraft(id, draftId))
          }}>
          <option value="">{t('Committed Project')}</option>
          {state?.drafts.map((draft) => <option key={draft.id} value={draft.id}>{draft.name}</option>)}
        </select>
      </label>
      {error && <p role="alert" className="text-destructive break-words">{error}</p>}
      {error && (
        <GlassButton size="sm" disabled={busy} onClick={() => void run(async () => {
          await refresh()
          return api.readDrafts(id)
        })}>
          {t('Reload drafts')}
        </GlassButton>
      )}
      {active && revisionId && (
        <DraftReview key={`review:${active.id}:${active.version}`} draft={active} preview={preview}
          disabled={disabled || saveState !== 'saved'} stale={active.baseRevisionId !== revisionId}
          revalidate={() => void run(() => api.revalidateDraft(id, active, revisionId))}
          review={(selection) => void run(async () => {
            setPreview(await api.previewDraft(id, active, selection))
          })}
          clear={() => setPreview(null)}
          commit={() => preview && void run(async () => {
            await api.commitDraft(id, preview.identity)
            await refresh()
            return api.readDrafts(id)
          })} />
      )}
      <form className="grid gap-2" onSubmit={(event) => { event.preventDefault(); void add() }}>
        <label className="grid gap-1">
          {t('New draft name')}
          <input className={FIELD} maxLength={100} required value={newName} disabled={disabled}
            onChange={(event) => setNewName(event.target.value)} />
        </label>
        <div className="flex flex-wrap gap-2">
          <GlassButton type="submit" size="sm" disabled={disabled || !newName.trim()}>{t('Create draft')}</GlassButton>
          {active && (
            <GlassButton type="button" size="sm" disabled={disabled || !newName.trim()}
              onClick={() => void add(active)}>{t('Duplicate draft')}</GlassButton>
          )}
        </div>
      </form>
      {active && (
        <DraftEditor key={`${active.id}:${active.version}`} draft={active} stale={active.baseRevisionId !== revisionId}
          disabled={disabled} duration={project.video.durationSec}
          save={(edit) => void run(() => api.editDraft(id, active.id, edit))}
          discard={() => void run(() => api.discardDraft(id, active.id))} />
      )}
    </section>
  )
}

function DraftReview({ draft, preview, disabled, stale, revalidate, review, clear, commit }: {
  draft: Draft
  preview: DraftPreview | null
  disabled: boolean
  stale: boolean
  revalidate: () => void
  review: (selected: string[]) => void
  clear: () => void
  commit: () => void
}) {
  const { t } = useI18n()
  const [excluded, setExcluded] = useState<string[]>([])
  if (stale) {
    return <GlassButton size="sm" disabled={disabled} onClick={revalidate}>{t('Revalidate draft')}</GlassButton>
  }
  if (!draft.cutIntervals.length) return null
  const selected = draft.cutIntervals.map((_, index) => `cut-${index}`).filter((id) => !excluded.includes(id))
  const intervals = (cuts: CutInterval[]) => cuts.map(({ start, end }) => `${start}–${end} s`).join(', ')

  return (
    <div className="grid gap-2 border-t pt-3">
      <fieldset className="grid gap-1" disabled={disabled}>
        <legend className="font-medium">{t('Review saved cuts')}</legend>
        {draft.cutIntervals.map((cut, index) => {
          const id = `cut-${index}`
          const checked = !excluded.includes(id)
          return (
            <label key={id} className="flex items-center gap-2">
              <input type="checkbox" checked={checked} onChange={() => {
                setExcluded(checked ? [...excluded, id] : excluded.filter((value) => value !== id))
                clear()
              }} />
              {intervals([cut])}
            </label>
          )
        })}
      </fieldset>
      <GlassButton size="sm" disabled={disabled || !selected.length} onClick={() => review(selected)}>
        {t('Preview selected cuts')}
      </GlassButton>
      {preview && (
        <div className="grid gap-2 border-t pt-2" aria-live="polite">
          <dl className="grid gap-1 break-words">
            <dt>{t('Current cuts')}</dt>
            <dd className="text-muted-foreground">{intervals(preview.beforeCutIntervals) || t('No cuts')}</dd>
            <dt>{t('Resulting cuts')}</dt>
            <dd className="text-muted-foreground">{intervals(preview.cutIntervals)}</dd>
            <dt>{t('Playback duration')}</dt>
            <dd className="tabular-nums">{preview.beforeDurationSec} s → {preview.afterDurationSec} s</dd>
          </dl>
          <p>{t('Cues overlapping selected cuts: {count}', { count: String(preview.affectedIds.length) })}</p>
          <GlassButton size="sm" disabled={disabled} onClick={commit}>{t('Confirm and commit')}</GlassButton>
        </div>
      )}
    </div>
  )
}

function DraftEditor({
  draft, stale, disabled, duration, save, discard,
}: {
  draft: Draft
  stale: boolean
  disabled: boolean
  duration: number
  save: (edit: Parameters<typeof api.editDraft>[2]) => void
  discard: () => void
}) {
  const { t } = useI18n()
  const [name, setName] = useState(draft.name)
  const [retained, setRetained] = useState(String(draft.retainedPauseSec))
  const [cuts, setCuts] = useState<CutInput[]>(
    draft.cutIntervals.map(({ start, end }) => ({ start: String(start), end: String(end) })),
  )
  const updateCut = (index: number, field: keyof CutInput, value: string) => {
    setCuts(cuts.map((cut, row) => row === index ? { ...cut, [field]: value } : cut))
  }

  return (
    <form className="grid gap-2 border-t pt-3" onSubmit={(event) => {
      event.preventDefault()
      const cutIntervals: CutInterval[] = cuts.map(({ start, end }) => ({ start: Number(start), end: Number(end) }))
      save({ name: name.trim(), retainedPauseSec: Number(retained), cutIntervals, version: draft.version })
    }}>
      <div className="grid gap-1">
        <span className="text-muted-foreground">{t('Base Revision')}</span>
        <code className="break-all text-xs">{draft.baseRevisionId}</code>
        {stale && <span role="status">{t('Draft playback is unavailable for this earlier revision')}</span>}
      </div>
      <label className="grid gap-1">
        {t('Draft name')}
        <input className={FIELD} required maxLength={100} disabled={disabled}
          value={name} onChange={(event) => setName(event.target.value)} />
      </label>
      <label className="grid gap-1">
        {t('Retained pause (seconds)')}
        <input className={FIELD} type="number" min="0" step="any" required disabled={disabled}
          value={retained} onChange={(event) => setRetained(event.target.value)} />
      </label>
      <fieldset className="grid gap-2" disabled={disabled}>
        <legend>{t('Cuts in source time (seconds)')}</legend>
        {cuts.map(({ start, end }, index) => (
          <div key={index} className="grid grid-cols-2 gap-2">
            <label className="min-w-0">{t('Start')}
              <input className={FIELD} type="number" min="0" max={duration} step="any" required
                value={start} onChange={(event) => updateCut(index, 'start', event.target.value)} />
            </label>
            <label className="min-w-0">{t('End')}
              <input className={FIELD} type="number" min="0" max={duration} step="any" required
                value={end} onChange={(event) => updateCut(index, 'end', event.target.value)} />
            </label>
            <GlassButton type="button" size="sm" className="col-span-2 justify-self-start"
              onClick={() => setCuts(cuts.filter((_, row) => index !== row))}>{t('Remove cut')}</GlassButton>
          </div>
        ))}
        <GlassButton type="button" size="sm" className="justify-self-start"
          onClick={() => setCuts([...cuts, { start: '', end: '' }])}>{t('Add cut')}</GlassButton>
      </fieldset>
      <div className="flex flex-wrap gap-2">
        <GlassButton type="submit" size="sm" disabled={disabled || !name.trim()}>{t('Save draft')}</GlassButton>
        <GlassButton type="button" size="sm" disabled={disabled} onClick={() => {
          if (window.confirm(t('Discard draft {name}?', { name: draft.name }))) discard()
        }}>{t('Discard draft')}</GlassButton>
      </div>
    </form>
  )
}
