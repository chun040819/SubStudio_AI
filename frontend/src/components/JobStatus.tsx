import { api, type Job, type JobType } from '@/api'
import { useState } from 'react'
import { Diagnostic } from '@/components/Diagnostic'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import { GlassDialog, GlassDialogClose, GlassDialogContent, GlassDialogFooter, GlassDialogTitle, GlassDialogTrigger } from '@/components/liquid-glass/glass-dialog'
import { type Message, useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

const names: Record<JobType, Message> = { generate: 'Generate', translate: 'Translate', polish: 'AI Polish', correct: 'Correction review', render: 'Render' }

const steps = new Map<string, Message>([
  ['extract', 'Extracting audio'],
  ['detect_silence', 'Detecting silence'],
  ['chunk', 'Splitting audio'],
  ['transcribe', 'Transcribing'],
  ['shape', 'Shaping Cues'],
  ['save', 'Saving Cues'],
  ['translate', 'Translating'],
  ['polish', 'Polishing Cues'],
  ['render', 'Rendering'],
])

const completions = new Map<string, Message>([
  ['No speech detected', 'No speech detected'],
  ['Nothing to translate', 'Nothing to translate'],
  ['No changes suggested', 'No readability changes suggested'],
])

function Retry({ job, cueCount }: { job: Job; cueCount: number }) {
  const { t } = useI18n()
  const controlJob = useStore((s) => s.controlJob)
  const startingJob = useStore((s) => s.startingJob)
  const replacesCues = job.type === 'generate' && job.step !== 'translate' && cueCount > 0

  if (!replacesCues) {
    return (
      <GlassButton size="sm" material="tinted" disabled={startingJob} onClick={() => void controlJob('retry')}>
        {t('Retry')}
      </GlassButton>
    )
  }

  return (
    <GlassDialog alert>
      <GlassDialogTrigger asChild disabled={startingJob}>
        <GlassButton size="sm" material="tinted" disabled={startingJob}>{t('Retry')}</GlassButton>
      </GlassDialogTrigger>
      <GlassDialogContent>
        <GlassDialogTitle>
          {t('Retry Generate and replace all {count} existing Cues, including your edits?', { count: cueCount })}
        </GlassDialogTitle>
        <GlassDialogFooter>
          <GlassDialogClose>{t('Cancel')}</GlassDialogClose>
          <GlassDialogClose variant="destructive" onClick={() => void controlJob('retry')}>{t('Retry')}</GlassDialogClose>
        </GlassDialogFooter>
      </GlassDialogContent>
    </GlassDialog>
  )
}

/** Step and progress of the Project's last Job, drawn over the preview. */
export function JobStatus({ job, cueCount, global = false }: { job: Job; cueCount: number; global?: boolean }) {
  const { t } = useI18n()
  const controlJob = useStore((s) => s.controlJob)
  const startingJob = useStore((s) => s.startingJob)
  const [controlError, setControlError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  const stop = async (action: 'pause' | 'cancel' | 'discard') => {
    if (!global) return controlJob(action)
    setSending(true)
    setControlError(null)
    try {
      await api.stopJob(job.id, action)
    } catch (error) {
      setControlError(String(error))
    } finally {
      setSending(false)
    }
  }
  if (!job.draftId && job.status === 'done' && job.message === 'Done') return null
  const recoverable = job.status === 'paused' || job.status === 'interrupted'
  const showProgress = job.status === 'running' || job.status === 'pausing' || recoverable
  const statuses: Partial<Record<Job['status'], Message>> = {
    pausing: 'Pausing', paused: 'Paused', interrupted: 'Interrupted', cancelled: 'Job cancelled',
  }
  const percent = Math.round(job.progress * 100)
  const message = statuses[job.status] ?? (showProgress
    ? steps.get(job.step) ?? 'Starting'
    : completions.get(job.message) ?? 'Job complete')
  const label = job.status === 'done' && job.draftName
    ? t(job.requiresRevalidation ? 'Revalidate draft {name} to review its results' : 'Results ready in draft {name}', { name: job.draftName })
    : t(message)
  const fraction = showProgress ? job.message.match(/\((\d+\/\d+)(?: batches)?\)$/)?.[1] : undefined

  return (
    <div className={global ? 'border-b bg-popover px-4 py-2 text-sm'
      : 'bg-popover/95 text-popover-foreground pointer-events-none absolute inset-x-4 top-4 z-10 max-h-[80%] overflow-auto rounded-xl border p-3 text-sm has-[details[open]]:pointer-events-auto'}>
      {controlError && <Diagnostic detail={controlError} />}
      {job.status === 'failed' ? (
        <div className="flex flex-wrap items-start justify-between gap-2">
          <Diagnostic detail={job.error} summary={t('{job} failed', { job: t(names[job.type]) })} />
          {!global && job.params && <div className="pointer-events-auto"><Retry job={job} cueCount={cueCount} /></div>}
        </div>
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p role="status">
              {label}
              {showProgress && job.draftName && ` · ${job.draftName}`}
              {fraction && ` (${fraction})`}
              {showProgress && ` — ${percent}%`}
            </p>
            {showProgress && (
              <div className="pointer-events-auto flex gap-2">
                {!global && job.status === 'running' && (
                  <GlassButton size="sm" disabled={startingJob} onClick={() => void stop('pause')}>{t('Pause')}</GlassButton>
                )}
                {!global && recoverable && job.params && (
                  <GlassButton size="sm" disabled={startingJob} onClick={() => void controlJob('resume')}>{t('Resume')}</GlassButton>
                )}
                <GlassButton size="sm" disabled={startingJob || sending}
                  onClick={() => void stop(recoverable ? 'discard' : 'cancel')}>
                  {t(recoverable ? 'Discard job' : 'Cancel job')}
                </GlassButton>
              </div>
            )}
          </div>
          {showProgress && <progress aria-label={t(message)} className="mt-2 h-2 w-full" value={job.progress} max={1} />}
        </>
      )}
    </div>
  )
}
