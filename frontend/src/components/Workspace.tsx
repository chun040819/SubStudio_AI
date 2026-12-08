import { useState } from 'react'
import { api, type Project } from '@/api'
import { Button } from '@/components/ui/button'
import { formatDuration } from '@/lib/format'
import { useStore } from '@/store'

export function Workspace({ project }: { project: Project }) {
  const close = useStore((s) => s.close)
  const [unplayable, setUnplayable] = useState(false)
  const { width, height, durationSec, codec, hasAudio } = project.video

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="flex items-center gap-3 border-b px-4 py-2">
        <Button variant="ghost" onClick={close}>
          ← Projects
        </Button>
        <h1 className="truncate font-medium">{project.name}</h1>
      </header>

      <div className="grid min-h-0 flex-1 grid-cols-[18rem_minmax(0,1fr)_16rem]">
        <aside className="text-muted-foreground overflow-y-auto border-r p-4 text-sm">No Cues yet.</aside>

        <main className="flex min-h-0 flex-col items-center justify-center gap-2 bg-black p-4">
          {/* object-contain letterboxes portrait and landscape without cropping. */}
          <video
            key={project.id}
            src={api.videoUrl(project.id)}
            className="min-h-0 w-full flex-1 object-contain"
            controls
            autoPlay
            playsInline
            onError={() => setUnplayable(true)}
          />
          {unplayable && (
            <p role="alert" className="text-destructive text-sm">
              This browser cannot play the video's codec ({codec}).
            </p>
          )}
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
