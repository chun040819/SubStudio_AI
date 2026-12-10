import { useEffect, useState } from 'react'
import { isRunning, type Cue, type Project } from '@/api'
import { CueTimeline } from '@/components/CueTimeline'
import { CueList } from '@/components/CueList'
import { DisplayModeToggle } from '@/components/DisplayModeToggle'
import { ExportMenu } from '@/components/ExportMenu'
import { GenerateControl } from '@/components/GenerateControl'
import { JobStatus } from '@/components/JobStatus'
import { PolishControl } from '@/components/PolishControl'
import { Preview } from '@/components/Preview'
import { StylePanel } from '@/components/StylePanel'
import { TranslateControl } from '@/components/TranslateControl'
import { Button } from '@/components/ui/button'
import { formatDuration } from '@/lib/format'
import { useStore } from '@/store'

const NO_CUES: Cue[] = []

function ProjectName({ name, locked }: { name: string; locked: boolean }) {
  const edit = useStore((s) => s.edit)
  const [draft, setDraft] = useState(name)
  const commit = () => {
    const trimmed = draft.trim()
    if (trimmed && trimmed !== name) edit({ name: trimmed })
    else setDraft(name)
  }
  return (
    <input
      aria-label="Project name"
      value={draft}
      disabled={locked}
      onChange={(event) => setDraft(event.target.value)}
      onBlur={commit}
      onKeyDown={(event) => event.key === 'Enter' && event.currentTarget.blur()}
      className="min-w-0 truncate rounded bg-transparent px-1 font-medium hover:bg-accent focus:bg-background"
    />
  )
}

function SaveIndicator() {
  const state = useStore((s) => s.saveState)
  const label = { saved: 'Saved', saving: 'Saving…', failed: 'Not saved' }[state]
  return (
    <span aria-live="polite" className={`text-xs ${state === 'failed' ? 'text-destructive' : 'text-muted-foreground'}`}>
      {label}
    </span>
  )
}

export function Workspace({ project }: { project: Project }) {
  const close = useStore((s) => s.close)
  const refresh = useStore((s) => s.refresh)
  const error = useStore((s) => s.error)
  const startingJob = useStore((s) => s.startingJob)
  const { width, height, durationSec, codec, hasAudio } = project.video
  const cues = project.cues ?? NO_CUES
  const running = isRunning(project)
  const locked = running || startingJob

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
        <ProjectName key={project.name} name={project.name} locked={locked} />
        <SaveIndicator />
        <div className="ml-auto flex items-center gap-3">
          <GenerateControl project={project} />
          <TranslateControl project={project} />
          <PolishControl key={project.id} project={project} locked={locked} />
          <ExportMenu project={project} />
        </div>
      </header>
      {error && (
        <p role="alert" className="text-destructive border-b px-4 py-2 text-sm">
          {error}
        </p>
      )}

      <div className="grid min-h-0 flex-1 grid-cols-[18rem_minmax(0,1fr)_17rem]">
        <CueList
          cues={cues}
          locked={locked}
          sourceLang={project.sourceLang ?? null}
          targetLang={project.targetLang ?? null}
        />

        <main className="relative flex min-h-0 flex-col items-center gap-2 bg-black p-4">
          <Preview key={project.id} project={project} cues={cues} />
          {project.lastJob && <JobStatus job={project.lastJob} cueCount={cues.length} />}
        </main>

        <aside className="flex flex-col gap-6 overflow-y-auto border-l p-4">
          <DisplayModeToggle project={project} locked={locked} />
          <StylePanel project={project} locked={locked} />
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
      <CueTimeline cues={cues} duration={durationSec} />
    </div>
  )
}
