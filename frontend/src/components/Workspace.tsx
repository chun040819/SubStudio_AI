import type { AssistantScope } from '@/api'
import { TextField } from '@/components/fields'
import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { isRunning, isProjectLocked, type Cue, type DraftPreview, type CaptionOptions, type Project } from '@/api'
import { ASRReview } from '@/components/ASRReview'
import { ProjectAIPanel } from '@/components/ProjectAIPanel'
import { DraftPanel } from '@/components/DraftPanel'
import { FillerPanel } from '@/components/FillerPanel'
import { PausePanel } from '@/components/PausePanel'
import { JoinReview } from '@/components/JoinReview'
import { TimelineEditor } from '@/components/TimelineEditor'
import { CueList } from '@/components/CueList'
import { DisplayModeToggle } from '@/components/DisplayModeToggle'
import { ExportMenu } from '@/components/ExportMenu'
import { GenerateControl } from '@/components/GenerateControl'
import { JobStatus } from '@/components/JobStatus'
import { PolishControl } from '@/components/PolishControl'
import { CorrectionReview } from '@/components/CorrectionReview'
import { Preview } from '@/components/Preview'
import { ResegmentReview } from '@/components/ResegmentReview'
import { StylePanel } from '@/components/StylePanel'
import { TranslateControl } from '@/components/TranslateControl'
import { ArrowLeft, Bot, Info, Layers, Palette, Sparkles } from 'lucide-react'
import { Diagnostic } from '@/components/Diagnostic'
import { SettingsMenu } from '@/components/SettingsMenu'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Toggle } from '@/components/ui/toggle'
import { cn } from '@/lib/utils'
import { useDrafts } from '@/lib/drafts'
import { useI18n } from '@/lib/i18n'
import { formatDuration } from '@/lib/format'
import { useStore } from '@/store'

const NO_CUES: Cue[] = []

// Loaded the first time the Assistant opens.
const AssistantPanel = lazy(() => import('@/components/AssistantPanel').then((module) => ({ default: module.AssistantPanel })))

function ProjectName({ name, locked }: { name: string; locked: boolean }) {
  const { t } = useI18n()
  const edit = useStore((s) => s.edit)
  const [draft, setDraft] = useState(name)
  const commit = () => {
    const trimmed = draft.trim()
    if (trimmed && trimmed !== name) edit({ name: trimmed })
    else setDraft(name)
  }
  return (
    <TextField
      aria-label={t('Project name')}
      value={draft}
      disabled={locked}
      onValueChange={(value) => setDraft(value)}
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key !== 'Enter' || event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return
        event.currentTarget.blur()
      }}
      className="h-8 w-56 min-w-0 border-transparent bg-transparent font-medium shadow-none hover:border-input focus-visible:border-ring dark:bg-transparent"
    />
  )
}

function SaveIndicator() {
  const state = useStore((s) => s.saveState)
  const { t } = useI18n()
  const labels = { saved: 'Saved', saving: 'Saving…', failed: 'Not saved' } as const
  return (
    <span aria-live="polite" className={cn('flex items-center gap-1.5 text-xs', state === 'failed' ? 'text-destructive' : 'text-muted-foreground')}>
      <span aria-hidden className={cn('size-1.5 rounded-full', state === 'saved' ? 'bg-success' : state === 'saving' ? 'bg-warning motion-safe:animate-pulse' : 'bg-destructive')} />
      {t(labels[state])}
    </span>
  )
}

export function Workspace({ project }: { project: Project }) {
  const { t } = useI18n()
  const close = useStore((s) => s.close)
  const refresh = useStore((s) => s.refresh)
  const error = useStore((s) => s.error)
  const startingJob = useStore((s) => s.startingJob)
  const { width, height, durationSec, codec, hasAudio } = project.video
  const [captions, setCaptions] = useState<CaptionOptions>({ semanticStyle: 'minimal' })
  const cues = project.cues ?? NO_CUES
  const running = isRunning(project)
  const locked = isProjectLocked(project) || startingJob
  const drafts = useDrafts(project.id, project.lastJob)
  const lockedDraftId = running ? project.lastJob?.draftId : undefined
  const previewDraft = drafts.active?.baseRevisionId === project.revisionId ? drafts.active : undefined
  const [review, setReview] = useState<DraftPreview | null>(null)
  const [assistant, setAssistant] = useState(false)
  const [assistantScope, setAssistantScope] = useState<AssistantScope>()
  const assistantCueIds = assistantScope && 'cueIds' in assistantScope ? assistantScope.cueIds : []
  const toggleAssistantCue = (id: string) => {
    const ids = assistantCueIds.includes(id) ? assistantCueIds.filter((cueId) => cueId !== id) : [...assistantCueIds, id]
    setAssistantScope(ids.length ? { cueIds: ids } : undefined)
  }
  const preview = review && previewDraft && review.identity.draftId === previewDraft.id
    && review.identity.draftVersion === previewDraft.version
    && review.identity.baseRevision === project.revisionId ? review : null
  // Kept stable between renders: the Preview restarts its playback loop whenever the cuts change.
  const committedCuts = project.cutIntervals
  const draftCuts = previewDraft?.cutIntervals
  const playbackCuts = useMemo(
    () => preview?.cutIntervals ?? [...(committedCuts ?? []), ...(draftCuts ?? [])],
    [preview?.cutIntervals, committedCuts, draftCuts],
  )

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

  const sidebarTab = 'shrink-0 basis-0 flex-1 gap-1.5 px-1.5 text-xs'

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
      <header className="bg-card sticky top-0 z-20 flex flex-col border-b">
        <div className="flex h-12 items-center gap-2 px-3">
          <Button variant="ghost" size="icon-sm" aria-label={t('Back to Projects')} title={t('Back to Projects')} onClick={close}>
            <ArrowLeft />
          </Button>
          <ProjectName key={project.name} name={project.name} locked={locked} />
          <SaveIndicator />
          <div className="ml-auto flex items-center gap-1.5">
            <Toggle variant="outline" size="sm" pressed={assistant} onPressedChange={setAssistant} aria-label={t('Assistant')}>
              <Bot />
              <span className="max-sm:sr-only">{t('Assistant')}</span>
            </Toggle>
            <ExportMenu project={project} captions={captions} />
            <SettingsMenu />
          </div>
        </div>
        <div role="toolbar" aria-label={t('AI tools')} className="flex items-center gap-1 overflow-x-auto border-t px-3 py-1.5 [scrollbar-width:none]">
          <GenerateControl project={project} />
          <Separator orientation="vertical" className="mx-1 data-vertical:h-5" />
          <ASRReview key={`asr-${project.id}`} project={project} locked={locked} />
          <TranslateControl project={project} draft={drafts.active} loadingDraft={drafts.busy} />
          <PolishControl key={project.id} project={project} locked={locked} />
          <CorrectionReview key={`fix-${project.id}`} project={project} locked={locked} />
          <ResegmentReview key={`seg-${project.id}`} project={project} locked={locked} />
          {!hasAudio && <Badge variant="outline" className="border-warning/40 text-warning ml-auto shrink-0">{t('This video has no audio track')}</Badge>}
        </div>
      </header>
      {error && <Diagnostic detail={error} className="border-b px-4 py-2" />}

      <div className={cn('grid min-h-0 flex-1 lg:min-h-[36rem] lg:overflow-hidden',
        assistant ? 'lg:grid-cols-[20rem_minmax(0,1fr)_19rem] 2xl:grid-cols-[22rem_minmax(0,1fr)_20rem_22rem]' : 'lg:grid-cols-[20rem_minmax(0,1fr)_19rem] xl:grid-cols-[22rem_minmax(0,1fr)_20rem]')}>
        <CueList
          cues={cues}
          assistantSelection={assistant ? {
            ids: assistantCueIds,
            toggle: toggleAssistantCue,
            selectText: (textRange) => setAssistantScope({ textRange }),
          } : undefined}
          locked={locked}
          sourceLang={project.sourceLang ?? null}
          targetLang={project.targetLang ?? null}
        />

        <main className="bg-stage text-stage-foreground relative order-first flex min-h-64 flex-col items-center gap-2 p-3 lg:order-none lg:min-h-0">
          {previewDraft && (
            <Badge variant="secondary" className="max-w-full truncate">
              {t('Draft playback: {name}', { name: previewDraft.name })}
            </Badge>
          )}
          <Preview key={project.id} project={project} cues={cues} cuts={playbackCuts} captions={captions} setCaptions={setCaptions} />
          {project.lastJob && <JobStatus job={project.lastJob} cueCount={cues.length} />}
        </main>

        <Tabs defaultValue="style" className={cn('min-h-0 gap-0 border-l bg-card', assistant && 'max-2xl:hidden')}>
          <TabsList className="m-3 mb-0 w-auto shrink-0">
            <TabsTrigger value="style" className={sidebarTab}><Palette />{t('Style')}</TabsTrigger>
            <TabsTrigger value="drafts" className={sidebarTab}><Layers />{t('Drafts')}</TabsTrigger>
            <TabsTrigger value="ai" className={sidebarTab}><Sparkles />{t('AI')}</TabsTrigger>
            <TabsTrigger value="info" className={sidebarTab}><Info />{t('Video info')}</TabsTrigger>
          </TabsList>
          {/* Panels stay mounted so a switch keeps their state; inactive ones are display:none. */}
          <TabsContent forceMount value="style" className="flex min-h-0 flex-col gap-6 overflow-y-auto p-4 data-[state=inactive]:hidden">
            <DisplayModeToggle project={project} locked={locked} />
            <StylePanel project={project} locked={locked} />
          </TabsContent>
          <TabsContent forceMount value="drafts" className="flex min-h-0 flex-col gap-6 overflow-y-auto p-4 data-[state=inactive]:hidden">
            <DraftPanel project={project} drafts={drafts} lockedDraftId={lockedDraftId} locked={locked} preview={preview} setPreview={setReview} />
            {hasAudio && <FillerPanel key={`${project.id}:${project.revisionId}`} project={project} drafts={drafts} locked={locked} />}
          </TabsContent>
          <TabsContent forceMount value="ai" className="flex min-h-0 flex-col gap-6 overflow-y-auto p-4 data-[state=inactive]:hidden">
            <ProjectAIPanel key={project.id} project={project} />
          </TabsContent>
          <TabsContent forceMount value="info" className="overflow-y-auto p-4 data-[state=inactive]:hidden">
            <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-3 text-sm">
              <dt className="text-muted-foreground">{t('Duration')}</dt>
              <dd className="tabular-nums">{formatDuration(durationSec)}</dd>
              <dt className="text-muted-foreground">{t('Resolution')}</dt>
              <dd className="tabular-nums">{width}×{height}</dd>
              <dt className="text-muted-foreground">{t('Codec')}</dt>
              <dd>{codec}</dd>
              <dt className="text-muted-foreground">{t('Audio')}</dt>
              <dd>{t(hasAudio ? 'Yes' : 'No audio track')}</dd>
            </dl>
          </TabsContent>
        </Tabs>
        {assistant && (
          <Suspense fallback={<div className="bg-card border-l" />}>
            <AssistantPanel key={project.id} project={project} draft={drafts.active} scope={assistantScope} setScope={setAssistantScope} onClose={() => setAssistant(false)} />
          </Suspense>
        )}
      </div>
      <TimelineEditor key={`timeline:${project.id}`} project={project} cues={cues} cuts={playbackCuts} drafts={drafts} locked={locked}
        onAssistantRange={assistant ? (interval) => setAssistantScope({ interval }) : undefined} />
      <JoinReview key={`join:${project.id}`} project={project} captions={captions} />
      <div className="bg-card border-t p-4">
        <PausePanel key={`pauses:${project.id}`} project={project} drafts={drafts} locked={locked} />
      </div>
    </div>
  )
}
