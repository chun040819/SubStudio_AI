import type { Job, JobType } from '@/api'
import { Button } from '@/components/ui/button'
import { useStore } from '@/store'

const NAMES: Record<JobType, string> = { generate: 'Generate', translate: 'Translate', render: 'Render' }

/** Step and progress of the Project's last Job, drawn over the preview. */
export function JobStatus({ job }: { job: Job }) {
  const retry = useStore((s) => s.retry)
  const startingJob = useStore((s) => s.startingJob)
  const percent = Math.round(job.progress * 100)
  if (job.status === 'done' && job.message === 'Done') return null

  return (
    <div className="bg-popover/90 text-popover-foreground pointer-events-none absolute inset-x-4 top-4 rounded-lg border p-3 text-sm">
      {job.status === 'failed' ? (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <p role="alert" className="text-destructive">
            {NAMES[job.type]} failed: {job.error}
          </p>
          {job.params && (
            <Button
              variant="outline"
              size="sm"
              className="pointer-events-auto"
              disabled={startingJob}
              onClick={() => void retry()}
            >
              Retry
            </Button>
          )}
        </div>
      ) : (
        <>
          <p role="status">
            {job.message}
            {job.status === 'running' && ` — ${percent}%`}
          </p>
          {job.status === 'running' && <progress className="mt-2 h-2 w-full" value={job.progress} max={1} />}
        </>
      )}
    </div>
  )
}
