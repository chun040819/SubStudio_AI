import { create } from 'zustand'
import {
  api,
  byStart,
  isNewCue,
  isProjectLocked,
  type ASRApply,
  type Cue,
  type CaptionOptions,
  type Health,
  type JobType,
  type JobAction,
  type Project,
  type ProjectEdit,
  type SourceLanguage,
  type StyleCatalog,
  type TargetLanguage,
  type TranslateParams,
  type PolishAction,
  type PolishSuggestions,
  type SegmentationApply,
  DEFAULT_FADES,
  fadeParams,
  type AudioFades,
} from '@/api'

type State = {
  health: Health | null
  /** Presets and shared layout; null until loaded. */
  styles: StyleCatalog | null
  projects: Project[]
  /** The Project open in the workspace; null shows the home screen. */
  current: Project | null
  uploading: boolean
  uploadProgress: number | null
  startingJob: boolean
  error: string | null
  checkHealth: () => Promise<void>
  loadStyles: () => Promise<void>
  loadProjects: () => Promise<void>
  upload: (file: File) => Promise<void>
  open: (project: Pick<Project, 'id'>) => Promise<void>
  /** Saves first; the Project stays open when that is refused. */
  close: () => Promise<void>
  remove: (id: string) => Promise<void>
  /** Generate Cues, and translate them too when given a target. */
  generate: (language: SourceLanguage, target: TargetLanguage | null) => Promise<void>
  translate: (params: TranslateParams, draftId?: string) => Promise<void>
  polish: () => Promise<void>
  findCorrections: (cueIds: string[]) => Promise<void>
  applyASRRun: (runId: string, decision: ASRApply, previewRevision: string) => Promise<void>
  applySegmentation: (decision: SegmentationApply, previewRevision: string) => Promise<boolean>
  reviewCandidates: (decision: { action: 'accept' | 'reject'; candidateIds: string[]; edits?: Record<string, string> }) => Promise<boolean>
  reviewPolish: (action: PolishAction, suggestions: PolishSuggestions) => Promise<void>
  /** Burn the subtitles of the current Display Mode into an MP4. */
  render: (options: CaptionOptions) => Promise<void>
  /** Audio fades beside each join, used by join review and by Render. */
  fades: AudioFades
  setFades: (fades: AudioFades) => void
  controlJob: (action: JobAction) => Promise<void>
  /** 'saving' covers both the 1 s debounce and the request in flight. */
  saveState: 'saved' | 'saving' | 'failed'
  /** Change the open Project's name, Cues, Display Mode or Subtitle Style; saved 1 s after the last edit. */
  edit: (fields: ProjectEdit, separate?: boolean) => void
  undo: () => void
  redo: () => void
  /** Protect (or unlock) exact text in a Cue; `selection` holds the browser's UTF-16 offsets. */
  protectText: (cueId: string, selection: { start: number; end: number; text: string }) => Promise<void>
  unlockText: (cueId: string, protectionId: string) => Promise<void>
  /** Save pending edits now. */
  flush: () => Promise<void>
  /** Fetch the open Project and, while its Job runs, its progress. */
  refresh: () => Promise<void>
}

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

// Only the newest refresh may write, so a slow older one cannot undo it.
let latestRefresh = 0
let saveTimer: number | undefined
// Bumped by every edit, so a save response only replaces Cues nobody touched since.
let revision = 0
let saving: Promise<void> = Promise.resolve()

/** Match temporary IDs to the IDs minted in the server's stable time order. */
function cueIdChanges(sent: Cue[], saved: Cue[]): Map<string, string> {
  const rename = new Map<string, string>()
  const ordered = [...sent].sort(byStart)
  ordered.forEach((cue, index) => {
    if (isNewCue(cue) && saved[index]) rename.set(cue.id, saved[index].id)
  })
  return rename
}

type Get = () => State
type Set = (partial: Partial<State>) => void

function queueEdit(get: Get, set: Set, current: Project, fields: ProjectEdit) {
  revision++
  set({ current: { ...current, ...fields }, saveState: 'saving' })
  window.clearTimeout(saveTimer)
  saveTimer = window.setTimeout(() => void get().flush(), 1000)
}

async function saveSeparateEdit(get: Get, set: Set, previous: Project, fields: ProjectEdit) {
  set({ startingJob: true })
  try {
    await get().flush()
    const current = get().current
    if (current?.id !== previous.id || get().saveState !== 'saved') return
    if (fields.cues) {
      // Flushing the prior edit can replace temporary Cue IDs.
      const ids = cueIdChanges(previous.cues ?? [], current.cues ?? [])
      fields = { ...fields, cues: fields.cues.map((cue) => ({ ...cue, id: ids.get(cue.id) ?? cue.id })) }
    }
    queueEdit(get, set, current, fields)
    await get().flush()
  } finally {
    set({ startingJob: false })
  }
}

async function moveHistory(get: Get, set: Set, direction: 'undo' | 'redo') {
  const { current, startingJob } = get()
  if (!current || isProjectLocked(current) || startingJob) return
  set({ startingJob: true, error: null })
  try {
    await get().flush()
    const open = get().current
    if (open?.id !== current.id || !open.revisionId || get().saveState !== 'saved') return
    if (!(direction === 'undo' ? open.canUndo : open.canRedo)) return
    const restored = await api.moveHistory(open.id, direction, open.revisionId)
    if (get().current?.id === open.id) {
      latestRefresh++
      set({ current: restored })
    }
  } catch (error) {
    if (get().current?.id === current.id) set({ error: message(error) })
  } finally {
    set({ startingJob: false })
  }
}

async function changeProtection(
  get: Get, set: Set, request: (id: string, revisionId: string) => Promise<Project>,
) {
  const { current, startingJob } = get()
  if (!current || isProjectLocked(current) || startingJob) return
  set({ startingJob: true, error: null })
  try {
    await get().flush()
    const open = get().current
    if (open?.id !== current.id || !open.revisionId || get().saveState !== 'saved') return
    const updated = await request(open.id, open.revisionId)
    if (get().current?.id === open.id) {
      latestRefresh++
      set({ current: updated })
    }
  } catch (error) {
    if (get().current?.id === current.id) set({ error: message(error) })
  } finally {
    set({ startingJob: false })
  }
}

async function submitJob(
  get: Get,
  set: Set,
  type: JobType,
  submit: (id: string) => Promise<{ jobId: string }>,
  draftId?: string,
): Promise<void> {
  const id = get().current?.id
  if (!id || get().startingJob) return
  set({ startingJob: true, error: null })
  try {
    // The Job reads the saved Project, so pending edits go first.
    if (get().saveState === 'failed') set({ saveState: 'saving' })
    await get().flush()
    if (get().current?.id !== id || get().saveState !== 'saved') return
    const { jobId } = await submit(id)
    const current = get().current
    if (current?.id === id) {
      // Locks the workspace and starts polling even if the next request fails.
      const lastJob = { id: jobId, type, draftId, status: 'running', step: '', progress: 0, message: 'Starting', error: null } as const
      set({ current: { ...current, lastJob } })
    }
  } catch (error) {
    if (get().current?.id === id) set({ error: message(error) })
  } finally {
    set({ startingJob: false })
  }
  if (get().current?.id === id) await get().refresh()
}

function startJob(get: Get, set: Set, job: Parameters<typeof api.startJob>[1]): Promise<void> {
  return submitJob(get, set, job.type, (id) => api.startJob(id, job), job.type === 'translate' ? job.draftId : undefined)
}

export const useStore = create<State>((set, get) => ({
  health: null,
  styles: null,
  projects: [],
  current: null,
  uploading: false,
  uploadProgress: null,
  startingJob: false,
  error: null,
  saveState: 'saved',

  edit: (fields, separate = false) => {
    const { current, startingJob } = get()
    if (!current || isProjectLocked(current) || startingJob) return
    if (separate) void saveSeparateEdit(get, set, current, fields)
    else queueEdit(get, set, current, fields)
  },
  undo: () => void moveHistory(get, set, 'undo'),
  redo: () => void moveHistory(get, set, 'redo'),
  protectText: (cueId, selection) =>
    changeProtection(get, set, (id, revision) => api.protectText(id, cueId, revision, selection)),
  unlockText: (cueId, protectionId) =>
    changeProtection(get, set, (id, revision) => api.unlockText(id, cueId, protectionId, revision)),
  flush: async () => {
    window.clearTimeout(saveTimer)
    saveTimer = undefined
    const closing = get().current
    if (!closing || get().saveState !== 'saving') return saving
    // Saves run one after another, each reading the Cues as the previous one left
    // them, so a new Cue is never given two IDs.
    saving = saving.then(async () => {
      const open = get().current
      if (open?.id !== closing.id || !open.revisionId || get().saveState !== 'saving') return
      const sent = open
      const revisionId = open.revisionId
      const sentRevision = revision
      try {
        const saved = await api.saveProject(sent.id, {
          name: sent.name,
          cues: sent.cues,
          displayMode: sent.displayMode,
          style: sent.style,
        }, revisionId)
        const { current } = get()
        if (current?.id !== sent.id) return
        latestRefresh++
        const rename = cueIdChanges(sent.cues ?? [], saved.cues ?? [])
        const rekey = (cues: Cue[]) => cues.map((cue) => {
          const id = rename.get(cue.id)
          return id ? { ...cue, id } : cue
        })
        if (revision === sentRevision) {
          set({ current: { ...saved, lastJob: current.lastJob }, saveState: 'saved' })
          return
        }
        set({ current: {
          ...current,
          revisionId: saved.revisionId,
          canUndo: saved.canUndo,
          canRedo: saved.canRedo,
          cues: rename.size && current.cues ? rekey(current.cues) : current.cues,
        } })
      } catch (error) {
        if (get().current?.id === sent.id) set({ saveState: 'failed', error: message(error) })
      }
    })
    await saving
  },

  checkHealth: async () => {
    try {
      set({ health: await api.health() })
    } catch (error) {
      set({ error: message(error) })
    }
  },
  loadStyles: async () => {
    try {
      set({ styles: await api.styles() })
    } catch (error) {
      set({ error: message(error) })
    }
  },
  loadProjects: async () => {
    try {
      set({ projects: await api.listProjects() })
    } catch (error) {
      set({ error: message(error) })
    }
  },
  upload: async (file) => {
    if (get().uploading) return
    set({ uploading: true, uploadProgress: null, error: null })
    try {
      const project = await api.createProject(file, (uploadProgress) => set({ uploadProgress }))
      set({ saveState: 'saved', current: project, projects: [project, ...get().projects] })
    } catch (error) {
      set({ error: message(error) })
    } finally {
      set({ uploading: false, uploadProgress: null })
    }
  },
  open: async (listed) => {
    set({ error: null })
    try {
      // A legacy Project is imported here, so a failure shows its reason and Open retries it.
      const project = await api.openProject(listed.id)
      set({ current: project, saveState: 'saved' })
    } catch (error) {
      set({ error: message(error) })
    }
  },
  generate: (language, target) => startJob(get, set, { type: 'generate', params: { language, target } }),
  translate: (params, draftId) => startJob(get, set, { type: 'translate', params, draftId }),
  polish: () => startJob(get, set, { type: 'polish' }),
  findCorrections: (cueIds) => cueIds.length
    ? startJob(get, set, { type: 'correct', params: { cueIds } })
    : Promise.resolve(),
  applyASRRun: async (runId, decision, previewRevision) => {
    const { current, startingJob } = get()
    if (!current || isProjectLocked(current) || startingJob) return
    set({ startingJob: true })
    try {
      await get().flush()
      const open = get().current
      if (open?.id !== current.id || open.revisionId !== previewRevision || get().saveState !== 'saved') {
        throw new Error('Review the current Project before applying ASR changes')
      }
      const applied = await api.applyASRRun(open.id, runId, decision, previewRevision)
      if (get().current?.id === open.id) {
        latestRefresh++
        set({ current: applied })
      }
    } catch (error) {
      await get().refresh()
      throw error
    } finally {
      set({ startingJob: false })
    }
  },
  applySegmentation: async (decision, previewRevision) => {
    const current = get().current
    if (!current || isProjectLocked(current) || get().startingJob) return false
    set({ startingJob: true, error: null })
    try {
      await get().flush()
      if (get().current?.id !== current.id || get().saveState !== 'saved') return false
      const applied = await api.applySegmentation(current.id, decision, previewRevision)
      if (get().current?.id === current.id) {
        latestRefresh++
        set({ current: applied })
      }
      return true
    } catch (error) {
      if (get().current?.id === current.id) {
        await get().refresh()
        if (get().current?.id === current.id) set({ error: message(error) })
      }
      return false
    } finally {
      set({ startingJob: false })
    }
  },
  reviewCandidates: async (decision) => {
    const current = get().current
    if (!current || isProjectLocked(current) || get().startingJob) return false
    set({ startingJob: true, error: null })
    try {
      if (get().saveState === 'failed') set({ saveState: 'saving' })
      await get().flush()
      const openProject = get().current
      if (openProject?.id !== current.id || !openProject.revisionId || get().saveState !== 'saved') return false
      const confirmCount = decision.action === 'accept' ? decision.candidateIds.length : undefined
      const reviewed = await api.reviewCandidates(current.id, { ...decision, confirmCount }, openProject.revisionId)
      if (get().current?.id === current.id) {
        latestRefresh++
        set({ current: reviewed })
      }
      return true
    } catch (error) {
      if (get().current?.id === current.id) {
        await get().refresh()
        if (get().current?.id === current.id) set({ error: message(error) })
      }
      return false
    } finally {
      set({ startingJob: false })
    }
  },
  reviewPolish: async (action, suggestions) => {
    const current = get().current
    if (!current || isProjectLocked(current) || get().startingJob) return
    set({ startingJob: true, error: null })
    try {
      if (get().saveState === 'failed') set({ saveState: 'saving' })
      await get().flush()
      const openProject = get().current
      if (openProject?.id !== current.id || !openProject.revisionId || get().saveState !== 'saved') return
      const reviewed = await api.reviewPolish(current.id, action, suggestions, openProject.revisionId)
      const open = get().current
      if (open?.id === current.id) {
        latestRefresh++
        set({ current: reviewed })
      }
    } catch (error) {
      if (get().current?.id === current.id) {
        await get().refresh()
        if (get().current?.id === current.id) set({ error: message(error) })
      }
    } finally {
      set({ startingJob: false })
    }
  },
  fades: DEFAULT_FADES,
  setFades: (fades) => set({ fades }),
  render: (options) =>
    startJob(get, set, {
      type: 'render', params: { ...options, displayMode: get().current?.displayMode ?? 'original', ...fadeParams(get().fades) },
    }),
  controlJob: async (action) => {
    const current = get().current
    const job = current?.lastJob
    if (!job || get().startingJob) return
    if (action === 'retry' || action === 'resume') {
      await submitJob(get, set, job.type, () => api.continueJob(job.id, action), job.draftId)
      return
    }
    set({ startingJob: true, error: null })
    try {
      await api.stopJob(job.id, action)
      if (current.id === get().current?.id) await get().refresh()
    } catch (error) {
      if (current.id === get().current?.id) set({ error: message(error) })
    } finally {
      set({ startingJob: false })
    }
  },
  refresh: async () => {
    const current = get().current
    if (!current) return
    const ticket = ++latestRefresh
    const startedRevision = revision
    const stale = () => ticket !== latestRefresh || get().current?.id !== current.id
    const polling = isProjectLocked(current)
    try {
      // A Job that cannot be read (e.g. replaced from another tab) falls back to the Project.
      const job = polling ? await api.readJob(current.lastJob!.id).catch(() => null) : null
      // The finished Job's Cues live in the Project document.
      const next = job && (job.status === 'running' || job.status === 'pausing')
        ? { ...current, lastJob: job }
        : await api.readProject(current.id)
      // Unsaved edits are newer than what the server holds.
      if (stale() || revision !== startedRevision || get().saveState !== 'saved') return
      // A successful poll clears the error left by an earlier failed one.
      const open = get().current
      if (open) set({ current: next, ...(polling && { error: null }) })
    } catch (error) {
      if (!stale()) set({ error: message(error) })
    }
  },
  close: async () => {
    if (get().startingJob) return
    set({ startingJob: true })
    try {
      await get().flush()
      // Allow reopening after a failed or stale save.
      if (get().saveState !== 'saving') {
        set({ current: null })
        await get().loadProjects()
      }
    } finally {
      set({ startingJob: false })
    }
  },
  remove: async (id) => {
    set({ error: null })
    try {
      await api.deleteProject(id)
    } catch (error) {
      set({ error: message(error) })
    }
    await get().loadProjects()
  },
}))
