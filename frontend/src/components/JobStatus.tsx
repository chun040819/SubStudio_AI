import type { Job, JobType } from '@/api'

const NAMES: Record<JobType, string> = { generate: 'Generate', translate: 'Translate', render: 'Render' }

/** Step and progress of the Project's last Job, drawn over the preview. */
export function JobStatus({ job }: { job: Job }) {
  const percent = Math.round(job.progress * 100)
  if (job.status === 'done' && job.message === 'Done') return null

  return (
    <div className="bg-popover/90 text-popover-foreground pointer-events-none absolute inset-x-4 top-4 rounded-lg border p-3 text-sm">
      {job.status === 'failed' ? (
        <p role="alert" className="text-destructive">
          {NAMES[job.type]} failed: {job.error}
        </p>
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
