import type { Job, JobType } from '@/api'
import { Diagnostic } from '@/components/Diagnostic'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import { GlassDialog, GlassDialogClose, GlassDialogContent, GlassDialogFooter, GlassDialogTitle, GlassDialogTrigger } from '@/components/liquid-glass/glass-dialog'
import { type Message, useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

const names: Record<JobType, Message> = { generate: 'Generate', translate: 'Translate', polish: 'AI Polish', render: 'Render' }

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
  const retry = useStore((s) => s.retry)
  const startingJob = useStore((s) => s.startingJob)
  const replacesCues = job.type === 'generate' && job.step !== 'translate' && cueCount > 0

  if (!replacesCues) {
    return (
      <GlassButton size="sm" material="tinted" disabled={startingJob} onClick={() => void retry()}>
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
          <GlassDialogClose variant="destructive" onClick={() => void retry()}>{t('Retry')}</GlassDialogClose>
        </GlassDialogFooter>
      </GlassDialogContent>
    </GlassDialog>
  )
}

/** Step and progress of the Project's last Job, drawn over the preview. */
export function JobStatus({ job, cueCount }: { job: Job; cueCount: number }) {
  const { t } = useI18n()
  if (job.status === 'done' && job.message === 'Done') return null
  const running = job.status === 'running'
  const percent = Math.round(job.progress * 100)
  const message = running ? steps.get(job.step) ?? 'Starting' : completions.get(job.message) ?? 'Job complete'
  const fraction = running ? job.message.match(/\((\d+\/\d+)(?: batches)?\)$/)?.[1] : undefined

  return (
    <div className="bg-popover/95 text-popover-foreground pointer-events-none absolute inset-x-4 top-4 z-10 max-h-[80%] overflow-auto rounded-xl border p-3 text-sm has-[details[open]]:pointer-events-auto">
      {job.status === 'failed' ? (
        <div className="flex flex-wrap items-start justify-between gap-2">
          <Diagnostic detail={job.error} summary={t('{job} failed', { job: t(names[job.type]) })} />
          {job.params && <div className="pointer-events-auto"><Retry job={job} cueCount={cueCount} /></div>}
        </div>
      ) : (
        <>
          <p role="status">
            {t(message)}
            {fraction && ` (${fraction})`}
            {running && ` — ${percent}%`}
          </p>
          {running && <progress aria-label={t(message)} className="mt-2 h-2 w-full" value={job.progress} max={1} />}
        </>
      )}
    </div>
  )
}
