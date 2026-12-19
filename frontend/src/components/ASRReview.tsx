import { useConfirm } from '@/components/Confirm'
import { useEffect, useState } from 'react'
import { CheckField, SelectField } from '@/components/fields'
import { api, type ASRApply, type ASRComparison, type ASRRun, type Cue, type Project } from '@/api'
import { AudioLines } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
import { formatTime } from '@/lib/format'
import { type Message, useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

const labels = {
  unchanged: 'No change',
  matched: 'Changed',
  split: 'Split Cue',
  merged: 'Merged Cues',
  uncertain: 'Needs review',
} as const satisfies Record<string, Message>

function CueExcerpt({ title, cues }: { title: string; cues: (Cue & { importedText?: boolean })[] }) {
  const { t } = useI18n()
  return (
    <div className="min-w-0">
      <h4 className="text-muted-foreground text-xs font-medium">{title}</h4>
      {cues.length === 0 && <p className="text-muted-foreground mt-1 text-sm">{t('No Cues')}</p>}
      {cues.map((cue) => (
        <div key={cue.id} className="mt-1 text-sm">
          <span className="text-muted-foreground text-xs tabular-nums">
            {formatTime(cue.start)} – {formatTime(cue.end)}
            {cue.importedText && <> · {t('Imported text')}</>}
          </span>
          <p className="whitespace-pre-line wrap-break-word">{cue.text}</p>
          {cue.translation && <p className="text-muted-foreground whitespace-pre-line wrap-break-word">{cue.translation}</p>}
        </div>
      ))}
    </div>
  )
}

function Review({ project, locked }: { project: Project; locked: boolean }) {
  const { t, language } = useI18n()
  const [confirm, confirmDialog] = useConfirm()
  const apply = useStore((s) => s.applyASRRun)
  const flush = useStore((s) => s.flush)
  const [runs, setRuns] = useState<ASRRun[]>([])
  const [originalAvailable, setOriginalAvailable] = useState<boolean>()
  const [runId, setRunId] = useState('')
  const [base, setBase] = useState('')
  const [preview, setPreview] = useState<ASRComparison>()
  const [selected, setSelected] = useState<number[]>([])
  const [showUnchanged, setShowUnchanged] = useState(false)
  const [error, setError] = useState('')
  const { id, revisionId } = project

  useEffect(() => {
    let active = true
    void api.readASRRuns(id).then(({ runs, originalRawAvailable }) => {
      if (!active) return
      setRuns(runs)
      setRunId(runs.at(-1)?.id ?? '')
      setOriginalAvailable(originalRawAvailable)
    }).catch((error: Error) => { if (active) setError(error.message) })
    return () => { active = false }
  }, [id])

  useEffect(() => {
    if (!runId || !revisionId) return
    const controller = new AbortController()
    setPreview(undefined)
    setSelected([])
    setError('')
    void api.compareASRRun(id, runId, base, revisionId, controller.signal).then((result) => {
      if (!controller.signal.aborted) setPreview(result)
    }).catch((error: Error) => { if (!controller.signal.aborted) setError(error.message) })
    return () => controller.abort()
  }, [id, revisionId, runId, base])

  const run = runs.find(({ id }) => id === runId)
  const groups = preview?.groups ?? []
  const changed = groups.filter(({ kind }) => kind !== 'unchanged')
  const current = !base && preview?.revisionId === revisionId
  const canApply = current && !locked

  async function submit(decision: ASRApply) {
    if (!canApply || !preview) return
    setError('')
    try {
      await apply(runId, decision, preview.revisionId)
    } catch (error) {
      setError(error instanceof Error && error.message === 'Review the current Project before applying ASR changes'
        ? t('Review the current Project before applying ASR changes')
        : String(error instanceof Error ? error.message : error))
    }
  }

  function runLabel(run: ASRRun) {
    return [new Date(run.createdAt).toLocaleString(language),
      run.model, run.language, t('{count} Cues', { count: run.cueCount })].filter(Boolean).join(' · ')
  }

  return (
    <>
      {confirmDialog}
      {originalAvailable === false && (
        <p className="text-muted-foreground text-sm">
          {t('Original ASR response unavailable.')}
        </p>
      )}
      {error && <p className="text-destructive text-sm" role="alert">{error}</p>}
      {originalAvailable !== undefined && !runs.length && <p className="text-sm">{t('No ASR Runs to compare yet.')}</p>}
      {run && (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            <SelectField
              label={t('Compare against')}
              className="w-full min-w-0"
              value={base}
              onChange={(value) => {
                setPreview(undefined)
                setBase(value)
                void flush()
              }}
              options={[{ value: '', label: t('Current Cues') },
                ...runs.filter(({ id }) => id !== runId).map((run) => ({ value: run.id, label: runLabel(run) }))]}
            />
            <SelectField
              label={t('ASR Run')}
              className="w-full min-w-0"
              value={runId}
              onChange={(value) => {
                setPreview(undefined)
                setRunId(value)
                if (base === value) setBase('')
              }}
              options={runs.map((run) => ({ value: run.id, label: runLabel(run) }))}
            />
          </div>
          {!run.rawAvailable && <p className="text-muted-foreground text-sm">{t('Raw response unavailable for this run.')}</p>}
          {preview && changed.length === 0 && <p className="text-sm">{t('No Cue differences.')}</p>}
          {groups.length > changed.length && (
            <CheckField checked={showUnchanged} onChange={setShowUnchanged} label={t('Show unchanged Cues')} />
          )}
          <div className="grid min-h-0 gap-2">
            {(showUnchanged ? groups : changed).map((group) => {
              const batchable = group.batchable
              return (
                <article key={group.id} className="defer-row rounded-lg border bg-card p-3">
                  <div className="mb-2 flex flex-wrap items-center gap-2 text-sm">
                    {canApply && batchable && group.kind !== 'unchanged' ? (
                      <CheckField
                        checked={selected.includes(group.id)}
                        onChange={(checked) =>
                          setSelected(checked ? [...selected, group.id] : selected.filter((id) => id !== group.id))}
                        label={t(labels[group.kind])}
                      />
                    ) : <span>{t(labels[group.kind])}</span>}
                    {group.protected && <Badge variant="outline" className="border-warning/40 text-warning">{t('Protected Cues')}</Badge>}
                    {group.kind !== 'unchanged' && group.before.some((cue) => cue.translation) &&
                      (group.before.length !== 1 || group.after.length !== 1 || group.before[0].text !== group.after[0].text) && (
                      <span className="text-muted-foreground text-xs">
                        {t(group.before.length === 1 && group.after.length === 1
                          ? 'Translation will be marked stale'
                          : 'Translations on replaced Cues will be removed')}
                      </span>
                    )}
                    {canApply && group.kind !== 'unchanged' && (
                      <Button size="sm" variant="outline" className="ml-auto" onClick={() => void (async () => {
                        if (group.protected && !(await confirm(t('Replace this group of protected Cues?')))) return
                        void submit({ mode: 'selected', groups: [group.id], confirmed: group.protected })
                      })()}>{t('Apply change')}</Button>
                    )}
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <CueExcerpt title={t(base ? 'Baseline Run' : 'Current Cues')} cues={group.before} />
                    <CueExcerpt title={t('ASR Run')} cues={group.after} />
                  </div>
                </article>
              )
            })}
          </div>
          {current && changed.length > 0 && (
            <div className="bg-background sticky bottom-0 flex flex-wrap items-center justify-end gap-2 border-t pt-3">
              <Button size="sm" variant="outline" disabled={!canApply} onClick={() => void (async () => {
                if (await confirm(t('Replace all Cue differences, including protected edits and uncertain matches?'))) {
                  void submit({ mode: 'full', confirmed: true })
                }
              })()}>{t('Replace all Cues')}</Button>
              <Button size="sm" disabled={!canApply || selected.length === 0} onClick={() =>
                void submit({ mode: 'batch', groups: selected })}>{t('Apply selected ({count})', { count: selected.length })}</Button>
            </div>
          )}
        </>
      )}
    </>
  )
}

export function ASRReview({ project, locked }: { project: Project; locked: boolean }) {
  const { t } = useI18n()
  const flush = useStore((s) => s.flush)
  const [open, setOpen] = useState(false)
  if (!project.hasAsrRuns && !project.originalAsr && !project.cues) return null
  return (
    <Dialog open={open} onOpenChange={(next) => {
      if (next) void flush()
      setOpen(next)
    }}>
      <DialogTrigger asChild>
        <Button size="sm" variant="ghost" disabled={locked}><AudioLines />{t('Compare ASR Runs')}</Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-4xl">
        <DialogHeader>
          <DialogTitle>{t('Compare ASR Runs')}</DialogTitle>
          <DialogDescription>{t('See how another transcription differs from your Cues and apply only the changes you want.')}</DialogDescription>
        </DialogHeader>
        <div className="-mx-1 flex max-h-[70dvh] flex-col gap-4 overflow-y-auto px-1">
          {open && <Review project={project} locked={locked} />}
        </div>
        <DialogFooter>
          <DialogClose asChild><Button variant="outline">{t('Close')}</Button></DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
