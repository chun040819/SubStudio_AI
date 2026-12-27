import {
  ArrowLeft, Captions, MessageCircle, Palette, Redo2, Scissors, Share, Sparkles, Undo2, type LucideIcon,
} from 'lucide-react'
import { Activity, lazy, Suspense, useEffect, useMemo, useState, type ReactNode } from 'react'
import {
  isProjectLocked, isRunning, type AssistantScope, type CaptionOptions, type Cue, type DraftPreview, type Project,
} from '@/api'
import { IconButton } from '@/components/AppButton'
import { ASRReview } from '@/components/ASRReview'
import { CorrectionReview } from '@/components/CorrectionReview'
import { CueList } from '@/components/CueList'
import { Diagnostic } from '@/components/Diagnostic'
import { DisplayModeToggle } from '@/components/DisplayModeToggle'
import { DraftPanel } from '@/components/DraftPanel'
import { ExportSection } from '@/components/ExportSection'
import { TextField } from '@/components/fields'
import { FillerPanel } from '@/components/FillerPanel'
import { GenerateControl } from '@/components/GenerateControl'
import { JobStatus } from '@/components/JobStatus'
import { JoinReview } from '@/components/JoinReview'
import { SettingsMenu } from '@/components/SettingsMenu'
import { PausePanel } from '@/components/PausePanel'
import { PolishControl } from '@/components/PolishControl'
import { CaptionMotion, Preview } from '@/components/Preview'
import { ProjectAIPanel } from '@/components/ProjectAIPanel'
import { ResegmentReview } from '@/components/ResegmentReview'
import { SegmentedTabs } from '@/components/SegmentedTabs'
import { StylePanel } from '@/components/StylePanel'
import { TimelineEditor } from '@/components/TimelineEditor'
import { Group } from '@/components/ToolRow'
import { TranslateControl } from '@/components/TranslateControl'
import { useDrafts } from '@/lib/drafts'
import { type Message, useI18n } from '@/lib/i18n'
import { useMediaQuery } from '@/lib/media'
import { projectHash, type Section, useRoute } from '@/lib/route'
import { useStore } from '@/store'

const AssistantPanel = lazy(() => import('@/components/AssistantPanel').then((module) => ({ default: module.AssistantPanel })))

const NO_CUES: Cue[] = []

const NAV: { section: Section; label: Message; icon: LucideIcon }[] = [
  { section: 'cues', label: 'Cues', icon: Captions },
  { section: 'tools', label: 'AI tools', icon: Sparkles },
  { section: 'style', label: 'Style', icon: Palette },
  { section: 'edit', label: 'Cutting', icon: Scissors },
  { section: 'export', label: 'Export', icon: Share },
]

const EDIT_VIEWS = ['drafts', 'pauses', 'fillers', 'joins'] as const
type EditView = (typeof EDIT_VIEWS)[number]
const EDIT_LABELS: Record<EditView, Message> = { drafts: 'Drafts', pauses: 'Pauses', fillers: 'Fillers', joins: 'Joins' }

/** Mounts its content the first time it is shown, then keeps its state while hidden without running its effects. */
function Pane({ shown, children }: { shown: boolean; children: ReactNode }) {
  const [visited, setVisited] = useState(shown)
  if (shown && !visited) setVisited(true)
  return visited || shown ? <Activity mode={shown ? 'visible' : 'hidden'}>{children}</Activity> : null
}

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
      title={name}
      value={draft}
      disabled={locked}
      onValueChange={(value) => setDraft(value)}
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key !== 'Enter' || event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return
        event.currentTarget.blur()
      }}
      className="ap-topbar-name"
    />
  )
}

function SaveIndicator() {
  const state = useStore((s) => s.saveState)
  const { t } = useI18n()
  const labels = { saved: 'Saved', saving: 'Saving…', failed: 'Not saved' } as const
  return (
    <span aria-live="polite" className={`text-xs whitespace-nowrap max-sm:sr-only ${state === 'failed' ? 'text-destructive' : 'text-muted-foreground'}`}>
      {t(labels[state])}
    </span>
  )
}

function History({ locked }: { locked: boolean }) {
  const { t } = useI18n()
  const undo = useStore((s) => s.undo)
  const redo = useStore((s) => s.redo)
  const canUndo = useStore((s) => !!s.current?.canUndo || s.saveState === 'saving')
  const canRedo = useStore((s) => !!s.current?.canRedo && s.saveState === 'saved')
  return (
    <>
      <IconButton label={t('Undo')} disabled={locked || !canUndo} onClick={undo}><Undo2 className="ap-icon" /></IconButton>
      <IconButton label={t('Redo')} disabled={locked || !canRedo} onClick={redo}><Redo2 className="ap-icon" /></IconButton>
    </>
  )
}

export function Workspace({ project }: { project: Project }) {
  const { t } = useI18n()
  const { section } = useRoute()
  const close = useStore((s) => s.close)
  const refresh = useStore((s) => s.refresh)
  const error = useStore((s) => s.error)
  const startingJob = useStore((s) => s.startingJob)
  const { hasAudio } = project.video
  const [captions, setCaptions] = useState<CaptionOptions>({ semanticStyle: 'minimal' })
  const cues = project.cues ?? NO_CUES
  const running = isRunning(project)
  const locked = isProjectLocked(project) || startingJob
  const drafts = useDrafts(project.id, project.lastJob)
  const lockedDraftId = running ? project.lastJob?.draftId : undefined
  const previewDraft = drafts.active?.baseRevisionId === project.revisionId ? drafts.active : undefined
  const [review, setReview] = useState<DraftPreview | null>(null)
  const [editView, setEditView] = useState<EditView>('drafts')

  // Wide screens show the Assistant beside the section; narrower ones show one of the two.
  const roomy = useMediaQuery('(width >= 80rem)')
  const [assistant, setAssistant] = useState(false)
  const [assistantInFront, setAssistantInFront] = useState(false)
  const assistantShown = assistant && (roomy || assistantInFront)
  const toggleAssistant = () => {
    setAssistant(!assistantShown)
    setAssistantInFront(!assistantShown)
  }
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
    document.title = `${project.name} — SubStudio AI`
    return () => { document.title = 'SubStudio AI' }
  }, [project.name])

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
    <>
      <header className="ap-topbar">
        <IconButton label={t('Projects')} onClick={() => void close()}><ArrowLeft className="ap-icon" /></IconButton>
        <ProjectName key={project.name} name={project.name} locked={locked} />
        <SaveIndicator />
        <div className="ap-topbar-actions">
          <History locked={locked} />
          <SettingsMenu className="max-sm:hidden" />
          <IconButton label={t('Assistant')} aria-pressed={assistantShown} onClick={toggleAssistant}><MessageCircle className="ap-icon" /></IconButton>
        </div>
      </header>
      {error && <Diagnostic detail={error} className="bg-card px-4 py-2" />}

      <div className="ap-work" data-section={section} data-assistant={assistant || undefined}
        data-view={assistantShown && !roomy ? 'assistant' : undefined}>
        <nav className="ap-nav" aria-label={t('Project sections')}>
          {NAV.map(({ section: target, label, icon: Icon }) => (
            <a key={target} className="ap-nav-item" href={projectHash(project.id, target)}
              aria-current={target === section && (roomy || !assistantShown) ? 'page' : undefined}
              onClick={() => setAssistantInFront(false)}>
              <Icon className="ap-icon" aria-hidden="true" />
              {t(label)}
            </a>
          ))}
        </nav>

        <div className="ap-stage">
          {previewDraft && (
            <span className="text-xs break-words">{t('Draft playback: {name}', { name: previewDraft.name })}</span>
          )}
          <Preview key={project.id} project={project} cues={cues} cuts={playbackCuts} captions={captions} />
          {project.lastJob && <JobStatus job={project.lastJob} cueCount={cues.length} />}
        </div>

        <TimelineEditor key={`timeline:${project.id}`} project={project} cues={cues} cuts={playbackCuts} drafts={drafts} locked={locked}
          showTools={section === 'edit'}
          onAssistantRange={assistant ? (interval) => setAssistantScope({ interval }) : undefined} />

        <main className="ap-panel">
          <Pane shown={section === 'cues'}>
            <CueList
              cues={cues}
              empty={<GenerateControl project={project} prominent />}
              assistantSelection={assistant ? {
                ids: assistantCueIds,
                toggle: toggleAssistantCue,
                selectText: (textRange) => setAssistantScope({ textRange }),
              } : undefined}
              locked={locked}
              sourceLang={project.sourceLang ?? null}
              targetLang={project.targetLang ?? null}
            />
          </Pane>

          <Pane shown={section === 'tools'}>
            <h1 className="ap-large-title">{t('AI tools')}</h1>
            <div className="ap-panel-body">
              <Group title={t('Transcription')}>
                <GenerateControl project={project} />
                <ASRReview project={project} locked={locked} />
              </Group>
              <Group title={t('Translate and refine')}>
                <TranslateControl project={project} draft={drafts.active} loadingDraft={drafts.busy} />
                <PolishControl project={project} locked={locked} />
                <CorrectionReview project={project} locked={locked} />
                <ResegmentReview project={project} locked={locked} />
              </Group>
              <Group title={t('Privacy')}>
                <ProjectAIPanel project={project} />
              </Group>
            </div>
          </Pane>

          <Pane shown={section === 'style'}>
            <h1 className="ap-large-title">{t('Style')}</h1>
            <div className="ap-panel-body">
              <Group form title={t('Display Mode')}>
                <DisplayModeToggle project={project} locked={locked} />
              </Group>
              <StylePanel project={project} locked={locked} />
              <CaptionMotion captions={captions} setCaptions={setCaptions} />
            </div>
          </Pane>

          <Pane shown={section === 'edit'}>
            <h1 className="ap-large-title">{t('Cutting')}</h1>
            <SegmentedTabs aria-label={t('Cutting tools')} value={editView} onValueChange={setEditView}
              options={EDIT_VIEWS.map((value) => ({ value, label: t(EDIT_LABELS[value]) }))} />
            <Pane shown={editView === 'drafts'}>
              <DraftPanel project={project} drafts={drafts} lockedDraftId={lockedDraftId} locked={locked} preview={preview} setPreview={setReview} />
            </Pane>
            <Pane shown={editView === 'pauses'}>
              <PausePanel project={project} drafts={drafts} locked={locked} />
            </Pane>
            <Pane shown={editView === 'fillers'}>
              {hasAudio
                ? <FillerPanel key={project.revisionId} project={project} drafts={drafts} locked={locked} />
                : <p className="ap-footnote">{t('This video has no audio track')}</p>}
            </Pane>
            <Pane shown={editView === 'joins'}>
              <JoinReview project={project} captions={captions} />
            </Pane>
          </Pane>

          <Pane shown={section === 'export'}>
            <h1 className="ap-large-title">{t('Export')}</h1>
            <div className="ap-panel-body">
              <ExportSection project={project} captions={captions} />
            </div>
          </Pane>
        </main>

        {assistant && (
          <Suspense fallback={<aside className="ap-assistant"><p role="status">{t('Loading…')}</p></aside>}>
            <AssistantPanel project={project} draft={drafts.active} scope={assistantScope} setScope={setAssistantScope}
              onClose={() => setAssistant(false)} />
          </Suspense>
        )}
      </div>
    </>
  )
}
