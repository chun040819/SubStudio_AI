import { type InterfaceLanguage, type Message, useI18n } from '@/lib/i18n'
import { useEffect, useRef, useState } from 'react'
import { ChevronRight, Trash2 } from 'lucide-react'
import type { Project } from '@/api'
import { Diagnostic } from '@/components/Diagnostic'
import { DiagnosticsPanel } from '@/components/DiagnosticsPanel'
import { SettingsMenu } from '@/components/SettingsMenu'
import { AppButton, IconButton } from '@/components/AppButton'
import { AlertBody, AppDialog, AppDialogClose, AppDialogContent, AppDialogTrigger } from '@/components/AppDialog'
import { Group } from '@/components/ToolRow'
import { formatDuration } from '@/lib/format'
import { useStore } from '@/store'

const steps: Message[] = ['Import a video', 'Generate Cues', 'Edit and translate', 'Style and export']

export function Home() {
  const { language, t } = useI18n()
  const projects = useStore((s) => s.projects)
  const uploading = useStore((s) => s.uploading)
  const uploadProgress = useStore((s) => s.uploadProgress)
  const error = useStore((s) => s.error)
  const loadProjects = useStore((s) => s.loadProjects)
  const upload = useStore((s) => s.upload)
  const [dragging, setDragging] = useState(false)
  const input = useRef<HTMLInputElement>(null)

  useEffect(() => {
    void loadProjects()
  }, [loadProjects])

  const take = (files: FileList | null) => {
    if (files?.[0]) void upload(files[0])
  }

  return (
    <main className="ap-home">
      <div>
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="ap-large-title">{t('Projects')}</h1>
        <div className="flex items-center gap-2">
          <DiagnosticsPanel />
          <SettingsMenu />
        </div>
      </header>

      <section
        aria-labelledby="video-import-title"
        data-dragging={dragging || undefined}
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
        className="ap-group ap-dropzone"
      >
        <h2 id="video-import-title" className="ap-sheet-title">{t('Drop a video here')}</h2>
        <p className="text-muted-foreground text-sm">{t('MP4, MOV or WebM with an audio track.')}</p>
        <AppButton variant="primary" className="mt-2" disabled={uploading} onClick={() => input.current?.click()}>
          {t(uploading ? 'Adding video…' : 'Choose video')}
        </AppButton>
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
            <progress aria-label={t('Video upload')} className="ap-progress" value={uploadProgress} max={100} />
          )}
        </div>
      )}

      {error && <Diagnostic detail={error} />}

      {projects.length === 0
        ? <p className="ap-footnote">{t('No Projects yet.')}</p>
        : (
          <Group title={t('Recent Projects')}>
            {projects.map((project) => <ProjectRow key={project.id} project={project} language={language} />)}
          </Group>
        )}

      <Group title={t('How it works')}>
        <ol>
          {steps.map((step, index) => (
            <li key={step} className="ap-row">
              <span className="text-muted-foreground tabular-nums">{index + 1}</span>
              <span className="ap-row-text">{t(step)}</span>
            </li>
          ))}
        </ol>
      </Group>
      </div>
    </main>
  )
}

function ProjectRow({ project, language }: { project: Project; language: InterfaceLanguage }) {
  const { t } = useI18n()
  const open = useStore((s) => s.open)
  const remove = useStore((s) => s.remove)
  const remover = (
    <AppDialog alert>
      <AppDialogTrigger>
        <IconButton label={`${t('Delete')} ${project.name}`} variant="destructive" className="mr-3"><Trash2 className="ap-icon" /></IconButton>
      </AppDialogTrigger>
      <AppDialogContent>
        <AlertBody title={t('Delete {name}?', { name: project.name })} detail={t('This deletes the Project and its files.')}>
          <AppDialogClose>{t('Cancel')}</AppDialogClose>
          <AppDialogClose variant="destructive" onClick={() => void remove(project.id)}>{t('Delete')}</AppDialogClose>
        </AlertBody>
      </AppDialogContent>
    </AppDialog>
  )

  if (project.unreadable) {
    return (
      <div className="ap-project flex items-center">
        <div className="ap-row min-w-0 flex-1">
          <span className="ap-row-text">
            <span className="ap-row-title break-words">{project.name}</span>
            <span className="text-destructive text-sm break-words">{t('This Project cannot be read: {reason}', { reason: project.unreadable })}</span>
          </span>
        </div>
        {remover}
      </div>
    )
  }

  const { width, height, durationSec } = project.video

  return (
    <div className="ap-project flex items-center">
      <button type="button" className="ap-row min-w-0 flex-1" onClick={() => void open(project)}>
        <span className="ap-row-text">
          <span className="ap-row-title break-words">{project.name}</span>
          <span className="ap-row-sub">
            {formatDuration(durationSec)} · {width}×{height} · {new Date(project.updatedAt).toLocaleString(language, { dateStyle: 'medium', timeStyle: 'short' })}
          </span>
        </span>
        <ChevronRight className="ap-icon ap-chevron" aria-hidden="true" />
      </button>
      {remover}
    </div>
  )
}
