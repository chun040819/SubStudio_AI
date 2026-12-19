import { useEffect, useRef, useState } from 'react'
import { Clapperboard, Film, MoreHorizontal, Trash2, Upload } from 'lucide-react'
import { useShallow } from 'zustand/react/shallow'

import type { Project } from '@/api'
import { Diagnostic } from '@/components/Diagnostic'
import { DiagnosticsPanel } from '@/components/DiagnosticsPanel'
import { SettingsMenu } from '@/components/SettingsMenu'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@/components/ui/empty'
import { Progress } from '@/components/ui/progress'
import { formatDuration } from '@/lib/format'
import { type InterfaceLanguage, type Message, useI18n } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { useStore } from '@/store'

const steps: Message[] = ['Import a video', 'Generate Cues', 'Edit and translate', 'Style and export']

export function Home() {
  const { language, t } = useI18n()
  const { projects, uploading, uploadProgress, error, loadProjects, upload } = useStore(useShallow((s) => ({
    projects: s.projects,
    uploading: s.uploading,
    uploadProgress: s.uploadProgress,
    error: s.error,
    loadProjects: s.loadProjects,
    upload: s.upload,
  })))
  const [dragging, setDragging] = useState(false)
  const input = useRef<HTMLInputElement>(null)

  useEffect(() => {
    void loadProjects()
  }, [loadProjects])

  const take = (files: FileList | null) => {
    if (files?.[0]) void upload(files[0])
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="flex h-14 shrink-0 items-center gap-3 border-b bg-card px-4 sm:px-6">
        <span className="bg-primary text-primary-foreground grid size-8 place-items-center rounded-lg" aria-hidden>
          <Clapperboard className="size-4" />
        </span>
        <h1 className="text-base font-semibold tracking-tight">SubStudio AI</h1>
        <div className="ml-auto flex items-center gap-1">
          <DiagnosticsPanel />
          <SettingsMenu />
        </div>
      </header>

      <main className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto grid w-full max-w-5xl gap-8 px-4 py-8 sm:px-6 lg:grid-cols-[minmax(0,1fr)_16rem]">
          <section aria-labelledby="video-import-title" className="flex flex-col gap-4">
            <div>
              <h2 id="video-import-title" className="text-2xl font-semibold tracking-tight">{t('Start a new Project')}</h2>
              <p className="text-muted-foreground mt-1 text-sm text-pretty">
                {t('Drop a video or choose a file. SubStudio transcribes it into Cues you can edit, translate, style and export.')}
              </p>
            </div>
            <div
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
              className={cn(
                'grid justify-items-center gap-3 rounded-xl border-2 border-dashed px-6 py-12 text-center motion-safe:transition-colors',
                dragging ? 'border-primary bg-accent' : 'border-input bg-card',
              )}
            >
              <span className="bg-accent text-accent-foreground grid size-12 place-items-center rounded-full" aria-hidden>
                <Upload className="size-5" />
              </span>
              <p className="font-medium">{t('Drop a video here')}</p>
              <p className="text-muted-foreground text-sm">{t('MP4, MOV or WebM with an audio track.')}</p>
              <Button className="mt-1" disabled={uploading} onClick={() => input.current?.click()}>
                <Upload data-icon="inline-start" />
                {t(uploading ? 'Adding video…' : 'Choose video')}
              </Button>
              {uploading && (
                <div className="mt-2 grid w-full max-w-sm gap-2 text-sm">
                  <p role="status" className="text-muted-foreground">
                    {uploadProgress === null
                      ? t('Reading video metadata…')
                      : uploadProgress === 100
                        ? t('Upload complete. Checking video…')
                        : t('Uploading video — {percent}%', { percent: uploadProgress })}
                  </p>
                  {uploadProgress !== null && <Progress aria-label={t('Video upload')} value={uploadProgress} />}
                </div>
              )}
            </div>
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
            {error && <Diagnostic detail={error} />}
          </section>

          <aside aria-labelledby="how-title" className="flex flex-col gap-3 lg:pt-16">
            <h2 id="how-title" className="text-muted-foreground text-xs font-medium tracking-wide uppercase">{t('How it works')}</h2>
            <ol className="grid gap-2">
              {steps.map((step, index) => (
                <li key={step} className="flex items-center gap-3 text-sm">
                  <span className="bg-muted text-muted-foreground grid size-6 shrink-0 place-items-center rounded-full text-xs font-medium tabular-nums"
                    aria-label={t('Step {n}', { n: index + 1 })}>
                    {index + 1}
                  </span>
                  {t(step)}
                </li>
              ))}
            </ol>
          </aside>

          <section aria-labelledby="recent-title" className="flex flex-col gap-3 lg:col-span-2">
            <div className="flex items-baseline justify-between gap-2">
              <h2 id="recent-title" className="text-lg font-semibold">{t('Recent Projects')}</h2>
              {projects.length > 0 && (
                <span className="text-muted-foreground text-sm">{t(projects.length === 1 ? '{count} Project' : '{count} Projects', { count: projects.length })}</span>
              )}
            </div>
            {projects.length === 0 ? (
              <Empty className="border">
                <EmptyHeader>
                  <EmptyMedia variant="icon"><Film /></EmptyMedia>
                  <EmptyTitle>{t('No Projects yet.')}</EmptyTitle>
                  <EmptyDescription>{t('MP4, MOV or WebM with an audio track.')}</EmptyDescription>
                </EmptyHeader>
              </Empty>
            ) : (
              <ul className="grid gap-2 sm:grid-cols-2">
                {projects.map((project) => (
                  <ProjectRow key={project.id} project={project} language={language} />
                ))}
              </ul>
            )}
          </section>
        </div>
      </main>
    </div>
  )
}

function ProjectRow({ project, language }: { project: Project; language: InterfaceLanguage }) {
  const { t } = useI18n()
  const open = useStore((s) => s.open)
  const remove = useStore((s) => s.remove)
  const [confirming, setConfirming] = useState(false)
  const readable = !project.unreadable

  return (
    <li className="bg-card hover:border-primary/40 relative flex items-center gap-3 rounded-xl border p-3 motion-safe:transition-colors">
      <span className="bg-muted text-muted-foreground grid size-10 shrink-0 place-items-center rounded-lg" aria-hidden>
        <Film className="size-4" />
      </span>
      <div className="min-w-0 flex-1">
        {readable ? (
          <button type="button" className="block w-full truncate text-left font-medium after:absolute after:inset-0 after:rounded-xl focus-visible:outline-none"
            aria-label={t('Open {name}', { name: project.name })} onClick={() => open(project)}>
            {project.name}
          </button>
        ) : (
          <p className="truncate font-medium">{project.name}</p>
        )}
        {readable ? (
          <p className="text-muted-foreground truncate text-xs tabular-nums">
            {formatDuration(project.video.durationSec)} · {project.video.width}×{project.video.height} ·{' '}
            {new Date(project.updatedAt).toLocaleString(language)}
          </p>
        ) : (
          <p className="text-destructive text-xs">{t('This Project cannot be read: {reason}', { reason: project.unreadable ?? '' })}</p>
        )}
      </div>
      {!readable && <Badge variant="destructive">{t('Unreadable')}</Badge>}
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="icon-sm" className="relative z-10" aria-label={t('More actions')}>
            <MoreHorizontal />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          {readable && <DropdownMenuItem onSelect={() => open(project)}>{t('Open')}</DropdownMenuItem>}
          <DropdownMenuItem variant="destructive" onSelect={() => setConfirming(true)}>
            <Trash2 />
            {t('Delete')}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('Delete {name}?', { name: project.name })}</AlertDialogTitle>
            <AlertDialogDescription>{t('This deletes the Project and its files.')}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('Cancel')}</AlertDialogCancel>
            <AlertDialogAction variant="destructive" onClick={() => void remove(project.id)}>{t('Delete')}</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </li>
  )
}
