import { useEffect, useRef, useState } from 'react'
import type { Project } from '@/api'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { formatDuration } from '@/lib/format'
import { useStore } from '@/store'

export function Home() {
  const { projects, uploading, uploadProgress, error, loadProjects, upload } = useStore()
  const [dragging, setDragging] = useState(false)
  const input = useRef<HTMLInputElement>(null)

  useEffect(() => {
    void loadProjects()
  }, [loadProjects])

  const take = (files: FileList | null) => {
    if (files?.[0]) void upload(files[0])
  }

  return (
    <main className="mx-auto w-full max-w-3xl flex-1 space-y-6 overflow-y-auto p-6">
      <h1 className="text-2xl font-semibold">SubStudio AI</h1>

      <button
        type="button"
        disabled={uploading}
        onClick={() => input.current?.click()}
        onDragOver={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault()
          setDragging(false)
          take(event.dataTransfer.files)
        }}
        className={`w-full rounded-xl border-2 border-dashed p-12 text-center transition-colors ${
          dragging ? 'border-primary bg-muted' : 'border-border'
        }`}
      >
        <p className="font-medium">{uploading ? 'Adding video…' : 'Drop a video here'}</p>
        <p className="text-muted-foreground text-sm">or click to choose an MP4, MOV or WebM file</p>
        <p className="text-muted-foreground text-sm">Up to 2 GB and 2 hours</p>
      </button>
      <input
        ref={input}
        type="file"
        accept=".mp4,.mov,.webm"
        hidden
        onChange={(event) => {
          take(event.target.files)
          event.target.value = ''
        }}
      />

      {uploading && (
        <div className="space-y-1 text-sm">
          <p role="status">
            {uploadProgress === null
              ? 'Reading video metadata…'
              : uploadProgress === 100
                ? 'Upload complete. Checking video…'
                : `Uploading video — ${uploadProgress}%`}
          </p>
          {uploadProgress !== null && (
            <progress aria-label="Video upload" className="h-2 w-full" value={uploadProgress} max={100} />
          )}
        </div>
      )}

      {error && (
        <p role="alert" className="text-destructive text-sm">
          {error}
        </p>
      )}

      <section className="space-y-2">
        <h2 className="font-medium">Recent Projects</h2>
        {projects.length === 0 && <p className="text-muted-foreground text-sm">No Projects yet.</p>}
        {projects.map((project) => (
          <ProjectRow key={project.id} project={project} />
        ))}
      </section>
    </main>
  )
}

function ProjectRow({ project }: { project: Project }) {
  const open = useStore((s) => s.open)
  const remove = useStore((s) => s.remove)
  const [confirming, setConfirming] = useState(false)
  const { width, height, durationSec } = project.video

  return (
    <Card className="flex-row items-center gap-3 px-4">
      <button type="button" className="min-w-0 flex-1 text-left" onClick={() => open(project)}>
        <p className="truncate font-medium">{project.name}</p>
        <p className="text-muted-foreground text-sm">
          {formatDuration(durationSec)} · {width}×{height} ·{' '}
          {new Date(project.updatedAt).toLocaleString('en-US')}
        </p>
      </button>
      <Button variant="outline" onClick={() => open(project)}>
        Open
      </Button>
      <Button
        variant={confirming ? 'destructive' : 'ghost'}
        onClick={() => (confirming ? void remove(project.id) : setConfirming(true))}
        onBlur={() => setConfirming(false)}
      >
        {confirming ? 'Confirm delete' : 'Delete'}
      </Button>
    </Card>
  )
}
