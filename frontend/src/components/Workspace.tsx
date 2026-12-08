import { useEffect } from 'react'
import { isRunning, type Cue, type Project } from '@/api'
import { CueList } from '@/components/CueList'
import { ExportMenu } from '@/components/ExportMenu'
import { GenerateControl } from '@/components/GenerateControl'
import { JobStatus } from '@/components/JobStatus'
import { Preview } from '@/components/Preview'
import { Button } from '@/components/ui/button'
import { formatDuration } from '@/lib/format'
import { useStore } from '@/store'

const NO_CUES: Cue[] = []

export function Workspace({ project }: { project: Project }) {
  const close = useStore((s) => s.close)
  const refresh = useStore((s) => s.refresh)
  const error = useStore((s) => s.error)
  const { width, height, durationSec, codec, hasAudio } = project.video
  const cues = project.cues ?? NO_CUES
  const running = isRunning(project)

  // The recent list may be out of date when a Project is opened from it.
  useEffect(() => {
    void refresh()
  }, [project.id, refresh])

  useEffect(() => {
    if (!running) return
    let stopped = false
    let timer: number
    const poll = async () => {
      await refresh()
      if (!stopped) timer = window.setTimeout(poll, 1000)
    }
    timer = window.setTimeout(poll, 1000)
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [running, project.id, refresh])

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="flex items-center gap-3 border-b px-4 py-2">
        <Button variant="ghost" onClick={close}>
          ← Projects
        </Button>
        <h1 className="truncate font-medium">{project.name}</h1>
        <GenerateControl project={project} />
        <div className="ml-auto">
          <ExportMenu project={project} />
        </div>
      </header>
      {error && (
        <p role="alert" className="text-destructive border-b px-4 py-2 text-sm">
          {error}
        </p>
      )}

      <div className="grid min-h-0 flex-1 grid-cols-[18rem_minmax(0,1fr)_16rem]">
        <CueList cues={cues} locked={running} />

        <main className="relative flex min-h-0 flex-col items-center gap-2 bg-black p-4">
          <Preview key={project.id} project={project} cues={cues} />
          {project.lastJob && <JobStatus job={project.lastJob} />}
        </main>

        <aside className="overflow-y-auto border-l p-4">
          <dl className="grid grid-cols-2 gap-y-2 text-sm">
            <dt className="text-muted-foreground">Duration</dt>
            <dd>{formatDuration(durationSec)}</dd>
            <dt className="text-muted-foreground">Resolution</dt>
            <dd>
              {width}×{height}
            </dd>
            <dt className="text-muted-foreground">Codec</dt>
            <dd>{codec}</dd>
            <dt className="text-muted-foreground">Audio</dt>
            <dd>{hasAudio ? 'Yes' : 'No audio track'}</dd>
          </dl>
        </aside>
      </div>
    </div>
  )
}
