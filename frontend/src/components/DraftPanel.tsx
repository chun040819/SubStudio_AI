import { useState } from 'react'
import { api, type Cue, type CutInterval, type Draft, type DraftPreview, type Project } from '@/api'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import type { useDrafts } from '@/lib/drafts'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

type CutInput = Record<keyof CutInterval, string>

const FIELD = 'w-full rounded-md border bg-background px-2 py-1.5'

export function DraftPanel({
  project, drafts, locked, lockedDraftId, preview, setPreview,
}: {
  project: Project
  drafts: ReturnType<typeof useDrafts>
  locked: boolean
  lockedDraftId?: string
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
  const activeLocked = active?.id === lockedDraftId && lockedDraftId !== undefined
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
      {activeLocked && <p role="status">{t('This draft has a running Job')}</p>}
      {active && revisionId && (
        <DraftReview key={`review:${active.id}:${JSON.stringify(active.cutIntervals)}`} draft={active} preview={preview} cues={project.cues}
          disabled={disabled || activeLocked || saveState !== 'saved'} stale={active.baseRevisionId !== revisionId}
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
          disabled={disabled || activeLocked} duration={project.video.durationSec}
          save={(edit) => void run(() => api.editDraft(id, active.id, edit))}
          discard={() => void run(() => api.discardDraft(id, active.id))} />
      )}
    </section>
  )
}

function DraftReview({ draft, preview, cues, disabled, stale, revalidate, review, clear, commit }: {
  draft: Draft
  preview: DraftPreview | null
  cues?: Cue[]
  disabled: boolean
  stale: boolean
  revalidate: () => void
  review: (selected: string[]) => void
  clear: () => void
  commit: () => void
}) {
  const { t } = useI18n()
  const [excluded, setExcluded] = useState(() => draft.cutIntervals
    .map((_, index) => `cut-${index}`).filter((id) => draft.selectedCutIds && !draft.selectedCutIds.includes(id)))
  const [includeTranslations, setIncludeTranslations] = useState(true)
  if (stale) {
    return <GlassButton size="sm" disabled={disabled} onClick={revalidate}>{t('Revalidate draft')}</GlassButton>
  }
  if (!draft.cutIntervals.length && !draft.translationProposal) return null
  const candidates = draft.cutIntervals.map((cut, index) => ({
    cut, id: `cut-${index}`, range: `${cut.start}:${cut.end}`,
  }))
  const selected = candidates.filter(({ id }) => !excluded.includes(id)).map(({ id }) => id)
  if (draft.translationProposal && includeTranslations) selected.push('translations')
  const intervals = (cuts: CutInterval[]) => cuts.map(({ start, end }) => `${start}–${end} s`).join(', ')
  const affected = new Set(preview?.affectedIds)

  return (
    <div className="grid gap-2 border-t pt-3">
      <fieldset className="grid gap-1" disabled={disabled}>
        <legend className="font-medium">{t('Review draft changes')}</legend>
        {candidates.map(({ cut, id, range }) => {
          const checked = !excluded.includes(id)
          return (
            <label key={range} className="flex items-center gap-2">
              <input type="checkbox" checked={checked} onChange={() => {
                setExcluded(checked ? [...excluded, id] : excluded.filter((value) => value !== id))
                clear()
              }} />
              {intervals([cut])}
            </label>
          )
        })}
        {draft.translationProposal && (
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={includeTranslations} onChange={(event) => {
              setIncludeTranslations(event.target.checked)
              clear()
            }} />
            {t('Include draft translations')}
          </label>
        )}
      </fieldset>
      <GlassButton size="sm" disabled={disabled || !selected.length} onClick={() => review(selected)}>
        {t('Preview selected changes')}
      </GlassButton>
      {preview && (
        <div className="grid gap-2 border-t pt-2" aria-live="polite">
          <dl className="grid gap-1 break-words">
            <dt>{t('Current cuts')}</dt>
            <dd className="text-muted-foreground">{intervals(preview.beforeCutIntervals) || t('No cuts')}</dd>
            <dt>{t('Resulting cuts')}</dt>
            <dd className="text-muted-foreground">{intervals(preview.cutIntervals)}</dd>
            <dt>{t('Playback duration')}</dt>
            <dd className="tabular-nums">{preview.duration.beforeUs / 1_000_000} s → {preview.duration.afterUs / 1_000_000} s</dd>
          </dl>
          <p>{t('Cues overlapping selected cuts: {count}', { count: String(preview.affectedIds.length) })}</p>
          {preview.warnings.includes('SOURCE_TIMED_CUES') && (
            <details className="min-w-0">
              <summary className="cursor-pointer">{t('Review overlapping Cues')}</summary>
              <p className="mt-1 text-muted-foreground">{t('Playback skips cuts. Cues use source timing.')}</p>
              <ul className="mt-1 max-h-40 overflow-y-auto break-words">
                {cues?.filter((cue) => affected.has(cue.id)).map((cue) => (
                  <li key={cue.id}>{intervals([cue])} · {cue.text}</li>
                ))}
              </ul>
            </details>
          )}
          {preview.translationProposal && (
            <details open>
              <summary>{t('Draft translations ({language})', { language: preview.translationProposal.targetLang })}</summary>
              <ul className="mt-1 max-h-40 overflow-y-auto break-words">
                {preview.translationProposal.cues.filter((cue) => cue.translation).map((cue) => (
                  <li key={cue.id}>{cue.text} · {cue.translation}</li>
                ))}
              </ul>
            </details>
          )}
          <GlassButton size="sm" disabled={disabled || !preview.eligible} onClick={commit}>{t('Confirm and commit')}</GlassButton>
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
