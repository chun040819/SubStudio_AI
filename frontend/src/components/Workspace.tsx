import type { AssistantScope } from '@/api'
import { TextField } from '@/components/fields'
import { useEffect, useMemo, useState } from 'react'
import { isRunning, isProjectLocked, type Cue, type DraftPreview, type CaptionOptions, type Project } from '@/api'
import { AssistantPanel } from '@/components/AssistantPanel'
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
import { ArrowLeft } from 'lucide-react'
import { Diagnostic } from '@/components/Diagnostic'
import { LanguageControl } from '@/components/LanguageControl'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import { useDrafts } from '@/lib/drafts'
import { useI18n } from '@/lib/i18n'
import { formatDuration } from '@/lib/format'
import { useStore } from '@/store'

const NO_CUES: Cue[] = []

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
      className="w-64 min-w-0"
    />
  )
}

function SaveIndicator() {
  const state = useStore((s) => s.saveState)
  const { t } = useI18n()
  const labels = { saved: 'Saved', saving: 'Saving…', failed: 'Not saved' } as const
  return (
    <span aria-live="polite" className={`text-xs ${state === 'failed' ? 'text-destructive' : 'text-muted-foreground'}`}>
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

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b bg-card px-4 py-2.5">
        <GlassButton size="sm" material="tinted" icon={<ArrowLeft />} iconPosition="start" onClick={close}>
          {t('Projects')}
        </GlassButton>
        <ProjectName key={project.name} name={project.name} locked={locked} />
        <SaveIndicator />
        <div className="ml-auto flex flex-wrap items-center gap-2">
          {!hasAudio && <span className="text-muted-foreground text-xs">{t('This video has no audio track')}</span>}
          <GenerateControl project={project} />
          <ASRReview key={`asr-${project.id}`} project={project} locked={locked} />
          <TranslateControl project={project} draft={drafts.active} loadingDraft={drafts.busy} />
          <PolishControl key={project.id} project={project} locked={locked} />
          <CorrectionReview key={`fix-${project.id}`} project={project} locked={locked} />
          <ResegmentReview key={`seg-${project.id}`} project={project} locked={locked} />
          <GlassButton size="sm" material="tinted" aria-pressed={assistant} onClick={() => setAssistant((open) => !open)}>
            {t('Assistant')}
          </GlassButton>
          <ExportMenu project={project} captions={captions} />
          <LanguageControl />
        </div>
      </header>
      {error && <Diagnostic detail={error} className="border-b px-4 py-2" />}

      <div className={`grid min-h-0 flex-1 overflow-y-auto lg:min-h-[36rem] lg:overflow-hidden ${assistant ? 'lg:grid-cols-[18rem_minmax(0,1fr)_17rem_20rem]' : 'lg:grid-cols-[18rem_minmax(0,1fr)_17rem]'}`}>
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

        <main className="relative order-first flex min-h-64 flex-col items-center gap-2 bg-black p-4 lg:order-none lg:min-h-0">
          {previewDraft && (
            <span className="max-w-full truncate text-xs text-white">
              {t('Draft playback: {name}', { name: previewDraft.name })}
            </span>
          )}
          <Preview key={project.id} project={project} cues={cues} cuts={playbackCuts} captions={captions} setCaptions={setCaptions} />
          {project.lastJob && <JobStatus job={project.lastJob} cueCount={cues.length} />}
        </main>

        <aside className="flex flex-col gap-6 overflow-y-auto border-l p-4">
          <ProjectAIPanel key={project.id} project={project} />
          <DraftPanel project={project} drafts={drafts} lockedDraftId={lockedDraftId} locked={locked} preview={preview} setPreview={setReview} />
          {hasAudio && <FillerPanel key={`${project.id}:${project.revisionId}`} project={project} drafts={drafts} locked={locked} />}
          <DisplayModeToggle project={project} locked={locked} />
          <StylePanel project={project} locked={locked} />
          <dl className="grid grid-cols-2 gap-y-2 text-sm">
            <dt className="text-muted-foreground">{t('Duration')}</dt>
            <dd>{formatDuration(durationSec)}</dd>
            <dt className="text-muted-foreground">{t('Resolution')}</dt>
            <dd>
              {width}×{height}
            </dd>
            <dt className="text-muted-foreground">{t('Codec')}</dt>
            <dd>{codec}</dd>
            <dt className="text-muted-foreground">{t('Audio')}</dt>
            <dd>{t(hasAudio ? 'Yes' : 'No audio track')}</dd>
          </dl>
        </aside>
        {assistant && <AssistantPanel key={project.id} project={project} draft={drafts.active} scope={assistantScope} setScope={setAssistantScope} onClose={() => setAssistant(false)} />}
      </div>
      <TimelineEditor key={`timeline:${project.id}`} project={project} cues={cues} cuts={playbackCuts} drafts={drafts} locked={locked}
        onAssistantRange={assistant ? (interval) => setAssistantScope({ interval }) : undefined} />
      <JoinReview key={`join:${project.id}`} project={project} captions={captions} />
      <PausePanel key={`pauses:${project.id}`} project={project} drafts={drafts} locked={locked} />
    </div>
  )
}
