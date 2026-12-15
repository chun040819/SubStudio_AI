import { type InterfaceLanguage, useI18n } from '@/lib/i18n'
import { useEffect, useRef, useState } from 'react'
import { Upload } from 'lucide-react'
import type { Project } from '@/api'
import { Diagnostic } from '@/components/Diagnostic'
import { DiagnosticsPanel } from '@/components/DiagnosticsPanel'
import { LanguageControl } from '@/components/LanguageControl'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import { GlassDialog, GlassDialogClose, GlassDialogContent, GlassDialogDescription, GlassDialogFooter, GlassDialogTitle, GlassDialogTrigger } from '@/components/liquid-glass/glass-dialog'
import { formatDuration } from '@/lib/format'
import { useStore } from '@/store'

export function Home() {
  const { language, t } = useI18n()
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
      <header className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold tracking-tight">SubStudio AI</h1>
        <div className="flex items-center gap-2">
          <DiagnosticsPanel />
          <LanguageControl />
        </div>
      </header>

      <section
        aria-labelledby="video-import-title"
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
        className={`grid justify-items-center gap-2 rounded-2xl border border-dashed px-5 py-9 text-center motion-safe:transition-colors ${
          dragging ? 'border-sky-300 bg-sky-900/30' : 'border-white/20 bg-card'
        }`}
      >
        <h2 id="video-import-title" className="text-lg font-semibold">{t('Drop a video here')}</h2>
        <p className="text-muted-foreground text-sm">{t('MP4, MOV or WebM with an audio track.')}</p>
        <GlassButton
          material="tinted"
          icon={<Upload />}
          iconPosition="start"
          className="mt-2 bg-sky-300 text-slate-950"
          disabled={uploading}
          onClick={() => input.current?.click()}
        >
          {t(uploading ? 'Adding video…' : 'Choose video')}
        </GlassButton>
      </section>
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
              ? t('Reading video metadata…')
              : uploadProgress === 100
                ? t('Upload complete. Checking video…')
                : t('Uploading video — {percent}%', { percent: uploadProgress })}
          </p>
          {uploadProgress !== null && (
            <progress aria-label={t('Video upload')} className="h-2 w-full" value={uploadProgress} max={100} />
          )}
        </div>
      )}

      {error && <Diagnostic detail={error} />}

      <section className="space-y-2">
        <h2 className="font-medium">{t('Recent Projects')}</h2>
        {projects.length === 0 && <p className="text-muted-foreground text-sm">{t('No Projects yet.')}</p>}
        {projects.map((project) => (
          <ProjectRow key={project.id} project={project} language={language} />
        ))}
      </section>
    </main>
  )
}

function ProjectRow({ project, language }: { project: Project; language: InterfaceLanguage }) {
  const { t } = useI18n()
  const open = useStore((s) => s.open)
  const remove = useStore((s) => s.remove)
  const remover = (
    <GlassDialog alert>
      <GlassDialogTrigger asChild>
        <GlassButton material="tinted" size="sm">{t('Delete')}</GlassButton>
      </GlassDialogTrigger>
      <GlassDialogContent>
        <GlassDialogTitle>{t('Delete {name}?', { name: project.name })}</GlassDialogTitle>
        <GlassDialogDescription>{t('This deletes the Project and its files.')}</GlassDialogDescription>
        <GlassDialogFooter>
          <GlassDialogClose>{t('Cancel')}</GlassDialogClose>
          <GlassDialogClose variant="destructive" onClick={() => void remove(project.id)}>
            {t('Delete')}
          </GlassDialogClose>
        </GlassDialogFooter>
      </GlassDialogContent>
    </GlassDialog>
  )

  if (project.unreadable) {
    return (
      <div className="flex flex-wrap items-center gap-2 rounded-xl border bg-card px-4 py-3">
        <div className="min-w-0 flex-1">
          <p className="truncate font-medium">{project.name}</p>
          <p className="text-sm text-red-300">{t('This Project cannot be read: {reason}', { reason: project.unreadable })}</p>
        </div>
        {remover}
      </div>
    )
  }

  const { width, height, durationSec } = project.video

  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl border bg-card px-4 py-3">
      <button type="button" className="min-w-0 flex-1 text-left" onClick={() => open(project)}>
        <p className="truncate font-medium">{project.name}</p>
        <p className="text-muted-foreground text-sm">
          {formatDuration(durationSec)} · {width}×{height} ·{' '}
          {new Date(project.updatedAt).toLocaleString(language)}
        </p>
      </button>
      <GlassButton material="tinted" size="sm" onClick={() => open(project)}>
        {t('Open')}
      </GlassButton>
      {remover}
    </div>
  )
}
