import { useConfirm } from '@/components/Confirm'
import { useState } from 'react'
import { Disclosure } from '@/components/Disclosure'
import { CheckField, SelectField, TextField } from '@/components/fields'
import { api, type Cue, type CutInterval, type Draft, type DraftPreview, type Project } from '@/api'
import { Plus, Trash2 } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import type { useDrafts } from '@/lib/drafts'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

type CutInput = Record<keyof CutInterval, string>

const FIELD = 'w-full'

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
      <div className="flex flex-col gap-0.5">
        <h3 className="text-sm font-semibold">{t('Draft Edit Plans')}</h3>
        <p className="text-muted-foreground text-xs">{t('Try alternative edits without touching the committed Project.')}</p>
      </div>
      <SelectField
        label={t('Active Draft')}
        className="w-full"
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
      {error && <p role="alert" className="text-destructive text-xs break-words">{error}</p>}
      {error && (
        <Button variant="outline" size="sm" className="self-start" disabled={busy} onClick={() => void run(async () => {
          await refresh()
          return api.readDrafts(id)
        })}>
          {t('Reload drafts')}
        </Button>
      )}
      {activeLocked && <Badge variant="outline" role="status" className="text-warning self-start">{t('This draft has a running Job')}</Badge>}
      {active && revisionId && (
        <DraftReview key={`review:${active.id}:${JSON.stringify(active.cutIntervals)}`} draft={active} preview={preview} cues={project.cues}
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
        <Label htmlFor={`new-draft-${id}`}>{t('New draft name')}</Label>
        <TextField id={`new-draft-${id}`} className={FIELD} maxLength={100} required value={newName} disabled={disabled}
          onValueChange={(value) => setNewName(value)} />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="outline" size="sm" disabled={disabled || !newName.trim()}><Plus />{t('Create draft')}</Button>
          {active && (
            <Button type="button" variant="ghost" size="sm" disabled={disabled || !newName.trim()}
              onClick={() => void add(active)}>{t('Duplicate draft')}</Button>
          )}
        </div>
      </form>
      {active && (
        <Disclosure summary={t('Edit draft')}>
        <DraftEditor key={`${active.id}:${active.version}`} draft={active} stale={active.baseRevisionId !== revisionId}
          disabled={disabled || activeLocked} duration={project.video.durationSec}
          save={(edit) => void run(() => api.editDraft(id, active.id, edit))}
          discard={() => void run(() => api.discardDraft(id, active.id))} />
        </Disclosure>
      )}
    </section>
  )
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
    return <Button variant="outline" size="sm" className="self-start" disabled={disabled} onClick={revalidate}>{t('Revalidate draft')}</Button>
  }
  if (!draft.cutIntervals.length && !draft.translationProposal) return null
  const candidates = draft.cutIntervals.map((cut, index) => ({
    cut, id: `cut-${index}`, range: `${cut.start}:${cut.end}`,
  }))
  const selected = draft.selectedCutIds ? [...draft.selectedCutIds] : candidates.map(({ id }) => id)
  if (draft.translationProposal && (draft.includeTranslations ?? true)) selected.push('translations')
  const toggle = (id: string) => selectChanges(
    selected.includes(id) ? selected.filter((value) => value !== id) : [...selected, id],
  )
  const intervals = (cuts: CutInterval[]) => cuts.map(({ start, end }) => `${start}–${end} s`).join(', ')
  const affected = new Set(preview?.affectedIds)

  return (
    <div className="bg-muted/40 grid gap-3 rounded-lg border p-3">
      <fieldset className="grid gap-2" disabled={disabled}>
        <legend className="mb-2 text-xs font-medium">{t('Review draft changes')}</legend>
        {candidates.map(({ cut, id, range }) => {
          const checked = selected.includes(id)
          return (
            <CheckField key={range} checked={checked} onChange={() => toggle(id)} label={intervals([cut])} />
          )
        })}
        {draft.translationProposal && (
          <CheckField checked={selected.includes('translations')} onChange={() => toggle('translations')}
            label={t('Include draft translations')} />
        )}
      </fieldset>
      <Button variant="outline" size="sm" disabled={disabled || !selected.length} onClick={() => review(selected)}>
        {t('Preview selected changes')}
      </Button>
      {preview && (
        <div className="grid gap-2 border-t pt-3 text-xs" aria-live="polite">
          <dl className="grid gap-1 break-words [&_dt]:font-medium">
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
                  <li key={cue.id} className="defer-row py-0.5 [contain-intrinsic-size:auto_none_auto_1.5rem]">{intervals([cue])} · {cue.text}</li>
                ))}
              </ul>
            </Disclosure>
          )}
          {preview.translationProposal && (
            <Disclosure defaultOpen summary={t('Draft translations ({language})', { language: preview.translationProposal.targetLang })}>
              <ul className="mt-1 max-h-40 overflow-y-auto break-words">
                {preview.translationProposal.cues.filter((cue) => cue.translation).map((cue) => (
                  <li key={cue.id} className="defer-row py-0.5 [contain-intrinsic-size:auto_none_auto_1.5rem]">{cue.text} · {cue.translation}</li>
                ))}
              </ul>
            </Disclosure>
          )}
          <Button size="sm" disabled={disabled || !preview.eligible} onClick={commit}>{t('Confirm and commit')}</Button>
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
    <form className="grid gap-3 pt-1" onSubmit={(event) => {
      event.preventDefault()
      const cutIntervals: CutInterval[] = cuts.map(({ start, end }) => ({ start: Number(start), end: Number(end) }))
      save({ name: name.trim(), retainedPauseSec: Number(retained), cutIntervals, version: draft.version })
    }}>
      <div className="grid gap-1 text-xs">
        <span className="text-muted-foreground">{t('Base Revision')}</span>
        <code className="bg-muted rounded px-1.5 py-0.5 font-mono break-all">{draft.baseRevisionId}</code>
        {stale && <span role="status" className="text-warning">{t('Draft playback is unavailable for this earlier revision')}</span>}
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor={`draft-name-${draft.id}`}>{t('Draft name')}</Label>
        <TextField id={`draft-name-${draft.id}`} className={FIELD} required maxLength={100} disabled={disabled}
          value={name} onValueChange={(value) => setName(value)} />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor={`draft-pause-${draft.id}`}>{t('Retained pause (seconds)')}</Label>
        <TextField id={`draft-pause-${draft.id}`} className={FIELD} type="number" min="0" step="any" required disabled={disabled}
          value={retained} onValueChange={(value) => setRetained(value)} />
      </div>
      <fieldset className="grid gap-2" disabled={disabled}>
        <legend className="mb-2 text-sm font-medium">{t('Cuts in source time (seconds)')}</legend>
        {cuts.map(({ start, end }, index) => (
          <div key={index} className="grid grid-cols-[1fr_1fr_auto] items-end gap-2">
            <label className="grid min-w-0 gap-1 text-xs">{t('Start')}
              <TextField className={FIELD} type="number" min="0" max={duration} step="any" required
                value={start} onValueChange={(value) => updateCut(index, 'start', value)} />
            </label>
            <label className="grid min-w-0 gap-1 text-xs">{t('End')}
              <TextField className={FIELD} type="number" min="0" max={duration} step="any" required
                value={end} onValueChange={(value) => updateCut(index, 'end', value)} />
            </label>
            <Button type="button" variant="ghost" size="icon" aria-label={t('Remove cut')} title={t('Remove cut')}
              onClick={() => setCuts(cuts.filter((_, row) => index !== row))}><Trash2 /></Button>
          </div>
        ))}
        <Button type="button" variant="outline" size="sm" className="justify-self-start"
          onClick={() => setCuts([...cuts, { start: '', end: '' }])}><Plus />{t('Add cut')}</Button>
      </fieldset>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" disabled={disabled || !name.trim()}>{t('Save draft')}</Button>
        <Button type="button" variant="destructive" size="sm" disabled={disabled} onClick={() => {
          void confirm(t('Discard draft {name}?', { name: draft.name })).then((ok) => { if (ok) discard() })
        }}>{t('Discard draft')}</Button>
      </div>
    </form>
    </>
  )
}
