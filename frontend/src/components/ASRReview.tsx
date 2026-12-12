import { useEffect, useState } from 'react'
import { api, type ASRApply, type ASRComparison, type ASRRun, type Cue, type Project } from '@/api'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import {
  GlassDialog, GlassDialogClose, GlassDialogContent, GlassDialogTitle, GlassDialogTrigger,
} from '@/components/liquid-glass/glass-dialog'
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
            <label className="flex min-w-0 flex-col gap-1 text-sm">
              {t('Compare against')}
              <select className="bg-background rounded-md border p-2" value={base} onChange={(event) => {
                setPreview(undefined)
                setBase(event.target.value)
                void flush()
              }}>
                <option value="">{t('Current Cues')}</option>
                {runs.filter(({ id }) => id !== runId).map((run) =>
                  <option key={run.id} value={run.id}>{runLabel(run)}</option>)}
              </select>
            </label>
            <label className="flex min-w-0 flex-col gap-1 text-sm">
              {t('ASR Run')}
              <select className="bg-background rounded-md border p-2" value={runId} onChange={(event) => {
                setPreview(undefined)
                setRunId(event.target.value)
                if (base === event.target.value) setBase('')
              }}>
                {runs.map((run) => <option key={run.id} value={run.id}>{runLabel(run)}</option>)}
              </select>
            </label>
          </div>
          {!run.rawAvailable && <p className="text-muted-foreground text-sm">{t('Raw response unavailable for this run.')}</p>}
          {preview && changed.length === 0 && <p className="text-sm">{t('No Cue differences.')}</p>}
          {groups.length > changed.length && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={showUnchanged} onChange={(event) => setShowUnchanged(event.target.checked)} />
              {t('Show unchanged Cues')}
            </label>
          )}
          <div className="grid min-h-0 gap-2 overflow-y-auto">
            {(showUnchanged ? groups : changed).map((group) => {
              const batchable = group.batchable
              return (
                <article key={group.id} className="rounded-lg border bg-background/40 p-3">
                  <div className="mb-2 flex flex-wrap items-center gap-2 text-sm">
                    {canApply && batchable && group.kind !== 'unchanged' ? (
                      <label className="flex items-center gap-2">
                        <input type="checkbox" checked={selected.includes(group.id)} onChange={(event) =>
                          setSelected(event.target.checked ? [...selected, group.id] : selected.filter((id) => id !== group.id))}
                        />
                        {t(labels[group.kind])}
                      </label>
                    ) : <span>{t(labels[group.kind])}</span>}
                    {group.protected && <span className="text-destructive text-xs">{t('Protected Cues')}</span>}
                    {group.kind !== 'unchanged' && group.before.some((cue) => cue.translation) &&
                      (group.before.length !== 1 || group.after.length !== 1 || group.before[0].text !== group.after[0].text) && (
                      <span className="text-muted-foreground text-xs">
                        {t(group.before.length === 1 && group.after.length === 1
                          ? 'Translation will be marked stale'
                          : 'Translations on replaced Cues will be removed')}
                      </span>
                    )}
                    {canApply && group.kind !== 'unchanged' && (
                      <GlassButton size="sm" className="ml-auto" onClick={() => {
                        if (group.protected && !window.confirm(t('Replace this group of protected Cues?'))) return
                        void submit({ mode: 'selected', groups: [group.id], confirmed: group.protected })
                      }}>{t('Apply change')}</GlassButton>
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
            <div className="flex flex-wrap items-center justify-end gap-2">
              <GlassButton size="sm" disabled={!canApply || selected.length === 0} onClick={() =>
                void submit({ mode: 'batch', groups: selected })}>{t('Apply selected ({count})', { count: selected.length })}</GlassButton>
              <GlassButton size="sm" disabled={!canApply} onClick={() => {
                if (window.confirm(t('Replace all Cue differences, including protected edits and uncertain matches?'))) {
                  void submit({ mode: 'full', confirmed: true })
                }
              }}>{t('Replace all Cues')}</GlassButton>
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
    <GlassDialog open={open} onOpenChange={(next) => {
      if (next) void flush()
      setOpen(next)
    }}>
      <GlassDialogTrigger asChild disabled={locked}>
        <GlassButton size="sm" disabled={locked}>{t('Compare ASR Runs')}</GlassButton>
      </GlassDialogTrigger>
      <GlassDialogContent className="max-h-[85dvh] w-[min(58rem,calc(100%-2rem))]! overflow-y-auto">
        <GlassDialogTitle>{t('Compare ASR Runs')}</GlassDialogTitle>
        {open && <Review project={project} locked={locked} />}
        <GlassDialogClose className="self-end">{t('Close')}</GlassDialogClose>
      </GlassDialogContent>
    </GlassDialog>
  )
}
