import { api, type Job, type JobType } from '@/api'
import { useState } from 'react'
import { Diagnostic } from '@/components/Diagnostic'
import { Pause, Play, RotateCcw, X } from 'lucide-react'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { Spinner } from '@/components/ui/spinner'
import { cn } from '@/lib/utils'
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
      <Button size="sm" disabled={startingJob} onClick={() => void controlJob('retry')}>
        <RotateCcw data-icon="inline-start" />
        {t('Retry')}
      </Button>
    )
  }

  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button size="sm" disabled={startingJob}>
          <RotateCcw data-icon="inline-start" />
          {t('Retry')}
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>
            {t('Retry Generate and replace all {count} existing Cues, including your edits?', { count: cueCount })}
          </AlertDialogTitle>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{t('Cancel')}</AlertDialogCancel>
          <AlertDialogAction variant="destructive" onClick={() => void controlJob('retry')}>{t('Retry')}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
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
    <div className={cn('text-sm', global
      ? 'border-b bg-accent/60 px-4 py-2'
      : 'bg-popover/95 text-popover-foreground pointer-events-none absolute inset-x-3 top-3 z-10 max-h-[80%] overflow-auto rounded-xl border p-3 shadow-lg backdrop-blur-sm has-[[data-state=open]]:pointer-events-auto')}>
      {controlError && <Diagnostic detail={controlError} />}
      {job.status === 'failed' ? (
        <div className="flex flex-wrap items-start justify-between gap-2">
          <Diagnostic detail={job.error} summary={t('{job} failed', { job: t(names[job.type]) })} />
          {!global && job.params && <div className="pointer-events-auto"><Retry job={job} cueCount={cueCount} /></div>}
        </div>
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p role="status" className="flex min-w-0 items-center gap-2">
              {job.status === 'running' && <Spinner className="text-primary shrink-0" />}
              <span className="min-w-0">
                {label}
                {showProgress && job.draftName && ` · ${job.draftName}`}
                {fraction && ` (${fraction})`}
              </span>
              {showProgress && <span className="text-muted-foreground tabular-nums">{percent}%</span>}
            </p>
            {showProgress && (
              <div className="pointer-events-auto flex gap-1">
                {!global && job.status === 'running' && (
                  <Button size="sm" variant="ghost" disabled={startingJob} onClick={() => void stop('pause')}>
                    <Pause data-icon="inline-start" />
                    {t('Pause')}
                  </Button>
                )}
                {!global && recoverable && job.params && (
                  <Button size="sm" variant="outline" disabled={startingJob} onClick={() => void controlJob('resume')}>
                    <Play data-icon="inline-start" />
                    {t('Resume')}
                  </Button>
                )}
                <Button size="sm" variant="ghost" disabled={startingJob || sending}
                  onClick={() => void stop(recoverable ? 'discard' : 'cancel')}>
                  <X data-icon="inline-start" />
                  {t(recoverable ? 'Discard job' : 'Cancel job')}
                </Button>
              </div>
            )}
          </div>
          {showProgress && <Progress aria-label={t(message)} className="mt-2" value={percent} />}
        </>
      )}
    </div>
  )
}
