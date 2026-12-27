import { useConfirm } from '@/components/Confirm'
import { useState } from 'react'
import { Disclosure } from '@/components/Disclosure'
import { CheckField, SelectField, TextField } from '@/components/fields'
import { api, type Cue, type CutInterval, type Draft, type DraftPreview, type Project } from '@/api'
import { AppButton } from '@/components/AppButton'
import type { useDrafts } from '@/lib/drafts'
import { type Message, useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

type CutInput = Record<keyof CutInterval, string>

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
    <section aria-label={t('Draft Edit Plans')} className="ap-group ap-form text-sm">
      <SelectField
        label={t('Active Draft')}
        value={active?.id ?? ''}
        disabled={disabled}
        onChange={(value) => {
          const draftId = value || null
          setPreview(null)
          void run(() => api.selectDraft(id, draftId))
        }}
        options={[{ value: '', label: t('Committed Project') },
          ...(state?.drafts.map((draft) => ({ value: draft.id, label: draft.name })) ?? [])]}
      />
      {error && <p role="alert" className="text-destructive break-words">{error}</p>}
      {error && (
        <AppButton disabled={busy} onClick={() => void run(async () => {
          await refresh()
          return api.readDrafts(id)
        })}>
          {t('Reload drafts')}
        </AppButton>
      )}
      {activeLocked && <p role="status">{t('This draft has a running Job')}</p>}
      {active && revisionId && (
        <DraftReview key={`review:${active.id}:${JSON.stringify([active.cutIntervals, active.timelineStep])}`} draft={active} preview={preview} cues={project.cues}
          disabled={disabled || activeLocked || saveState !== 'saved'} stale={active.baseRevisionId !== revisionId}
          revalidate={() => void run(() => api.revalidateDraft(id, active, revisionId))}
          review={(selection) => void run(async () => {
            setPreview(await api.previewDraft(id, active, selection))
          })}
          selectChanges={(selection) => {
            setPreview(null)
            void run(() => api.selectDraftChanges(id, active, selection))
          }}
          commit={() => preview && void run(async () => {
            await api.commitDraft(id, preview.identity)
            await refresh()
            return api.readDrafts(id)
          })} />
      )}
      <form className="grid gap-2" onSubmit={(event) => { event.preventDefault(); void add() }}>
        <label className="ap-label">
          <span>{t('New draft name')}</span>
          <TextField maxLength={100} required value={newName} disabled={disabled}
            onValueChange={(value) => setNewName(value)} />
        </label>
        <div className="flex flex-wrap gap-2">
          <AppButton type="submit" disabled={disabled || !newName.trim()}>{t('Create draft')}</AppButton>
          {active && (
            <AppButton type="button" disabled={disabled || !newName.trim()}
              onClick={() => void add(active)}>{t('Duplicate draft')}</AppButton>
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

const STEP_LABELS: Record<NonNullable<Draft['timelineStep']>['action'], Message> = {
  remove: 'Remove selection', keep: 'Keep only selection', trim: 'Keep only selection', restore: 'Restore cut',
}

function DraftReview({ draft, preview, cues, disabled, stale, revalidate, review, selectChanges, commit }: {
  draft: Draft
  preview: DraftPreview | null
  cues?: Cue[]
  disabled: boolean
  stale: boolean
  revalidate: () => void
  review: (selected: string[]) => void
  selectChanges: (selected: string[]) => void
  commit: () => void
}) {
  const { t } = useI18n()
  if (stale) {
    return <AppButton disabled={disabled} onClick={revalidate}>{t('Revalidate draft')}</AppButton>
  }
  const step = draft.timelineStep
  if (!draft.cutIntervals.length && !step && !draft.translationProposal) return null
  const candidates = draft.cutIntervals.map((cut, index) => ({
    cut, id: `cut-${index}`, range: `${cut.start}:${cut.end}`,
  }))
  const selected = draft.selectedCutIds ? [...draft.selectedCutIds]
    : [...candidates.map(({ id }) => id), ...(step ? ['timeline'] : [])]
  if (draft.translationProposal && (draft.includeTranslations ?? true)) selected.push('translations')
  const toggle = (id: string) => selectChanges(
    selected.includes(id) ? selected.filter((value) => value !== id) : [...selected, id],
  )
  const intervals = (cuts: CutInterval[]) => cuts.map(({ start, end }) => `${start}–${end} s`).join(', ')
  const affected = new Set(preview?.affectedIds)

  return (
    <div className="grid gap-2 border-t pt-3">
      <fieldset className="grid gap-1" disabled={disabled}>
        <legend className="font-medium">{t('Review draft changes')}</legend>
        {candidates.map(({ cut, id, range }) => {
          const checked = selected.includes(id)
          return (
            <CheckField key={range} checked={checked} onChange={() => toggle(id)} label={intervals([cut])} />
          )
        })}
        {step && (
          <CheckField checked={selected.includes('timeline')} onChange={() => toggle('timeline')}
            label={`${t(STEP_LABELS[step.action])}: ${intervals(step.sourceRangesUs.map(([start, end]) => ({ start: start / 1_000_000, end: end / 1_000_000 })))}`} />
        )}
        {draft.translationProposal && (
          <CheckField checked={selected.includes('translations')} onChange={() => toggle('translations')}
            label={t('Include draft translations')} />
        )}
      </fieldset>
      <AppButton disabled={disabled || !selected.length} onClick={() => review(selected)}>
        {t('Preview selected changes')}
      </AppButton>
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
            <Disclosure className="min-w-0" summary={t('Review overlapping Cues')}>
              <p className="mt-1 text-muted-foreground">{t('Playback skips cuts. Cues use source timing.')}</p>
              <ul className="mt-1 max-h-40 overflow-y-auto break-words">
                {cues?.filter((cue) => affected.has(cue.id)).map((cue) => (
                  <li key={cue.id}>{intervals([cue])} · {cue.text}</li>
                ))}
              </ul>
            </Disclosure>
          )}
          {preview.translationProposal && (
            <Disclosure defaultOpen summary={t('Draft translations ({language})', { language: preview.translationProposal.targetLang })}>
              <ul className="mt-1 max-h-40 overflow-y-auto break-words">
                {preview.translationProposal.cues.filter((cue) => cue.translation).map((cue) => (
                  <li key={cue.id}>{cue.text} · {cue.translation}</li>
                ))}
              </ul>
            </Disclosure>
          )}
          <AppButton variant="primary" disabled={disabled || !preview.eligible} onClick={commit}>{t('Confirm and commit')}</AppButton>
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
  const [confirm, confirmDialog] = useConfirm()
  const [name, setName] = useState(draft.name)
  const [retained, setRetained] = useState(String(draft.retainedPauseSec))
  const [cuts, setCuts] = useState<CutInput[]>(
    draft.cutIntervals.map(({ start, end }) => ({ start: String(start), end: String(end) })),
  )
  const updateCut = (index: number, field: keyof CutInput, value: string) => {
    setCuts(cuts.map((cut, row) => row === index ? { ...cut, [field]: value } : cut))
  }

  return (
    <>
    {confirmDialog}
    <form className="grid gap-2 border-t pt-3" onSubmit={(event) => {
      event.preventDefault()
      const cutIntervals: CutInterval[] = cuts.map(({ start, end }) => ({ start: Number(start), end: Number(end) }))
      save({
        name: name.trim(), retainedPauseSec: Number(retained), version: draft.version,
        // Sending cuts replaces a staged timeline edit, so a rename must not send an empty list.
        ...(!(draft.timelineStep && cutIntervals.length === 0) && { cutIntervals }),
      })
    }}>
      <div className="grid gap-1">
        <span className="text-muted-foreground">{t('Base Revision')}</span>
        <code className="break-all text-xs">{draft.baseRevisionId}</code>
        {stale && <span role="status">{t('Draft playback is unavailable for this earlier revision')}</span>}
      </div>
      <label className="ap-label">
        <span>{t('Draft name')}</span>
        <TextField required maxLength={100} disabled={disabled}
          value={name} onValueChange={(value) => setName(value)} />
      </label>
      <label className="ap-label">
        <span>{t('Retained pause (seconds)')}</span>
        <TextField type="number" min="0" step="any" required disabled={disabled}
          value={retained} onValueChange={(value) => setRetained(value)} />
      </label>
      <fieldset className="grid gap-2" disabled={disabled}>
        <legend>{t('Cuts in source time (seconds)')}</legend>
        {cuts.map(({ start, end }, index) => (
          <div key={index} className="grid grid-cols-2 gap-2">
            <label className="ap-label"><span>{t('Start')}</span>
              <TextField type="number" min="0" max={duration} step="any" required
                value={start} onValueChange={(value) => updateCut(index, 'start', value)} />
            </label>
            <label className="ap-label"><span>{t('End')}</span>
              <TextField type="number" min="0" max={duration} step="any" required
                value={end} onValueChange={(value) => updateCut(index, 'end', value)} />
            </label>
            <AppButton type="button" className="col-span-2 justify-self-start"
              onClick={() => setCuts(cuts.filter((_, row) => index !== row))}>{t('Remove cut')}</AppButton>
          </div>
        ))}
        <AppButton type="button" className="justify-self-start"
          onClick={() => setCuts([...cuts, { start: '', end: '' }])}>{t('Add cut')}</AppButton>
      </fieldset>
      <div className="flex flex-wrap gap-2">
        <AppButton type="submit" disabled={disabled || !name.trim()}>{t('Save draft')}</AppButton>
        <AppButton type="button" disabled={disabled} onClick={() => {
          void confirm(t('Discard draft {name}?', { name: draft.name })).then((ok) => { if (ok) discard() })
        }}>{t('Discard draft')}</AppButton>
      </div>
    </form>
    </>
  )
}
