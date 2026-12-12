import { create } from 'zustand'
import {
  api,
  byStart,
  isNewCue,
  isRunning,
  type Cue,
  type Health,
  type JobType,
  type Project,
  type ProjectEdit,
  type SourceLanguage,
  type StyleCatalog,
  type TargetLanguage,
  type TranslateParams,
  type PolishAction,
  type PolishSuggestions,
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
  open: (project: Project) => Promise<void>
  close: () => void
  remove: (id: string) => Promise<void>
  /** Generate Cues, and translate them too when given a target. */
  generate: (language: SourceLanguage, target: TargetLanguage | null) => Promise<void>
  translate: (params: TranslateParams) => Promise<void>
  polish: () => Promise<void>
  reviewPolish: (action: PolishAction, suggestions: PolishSuggestions) => Promise<void>
  /** Burn the subtitles of the current Display Mode into an MP4. */
  render: () => Promise<void>
  retry: () => Promise<void>
  /** 'saving' covers both the 1 s debounce and the request in flight. */
  saveState: 'saved' | 'saving' | 'failed'
  /** Change the open Project's name, Cues, Display Mode or Subtitle Style; saved 1 s after the last edit. */
  edit: (fields: ProjectEdit) => void
  pastCues: Cue[][]
  futureCues: Cue[][]
  undo: () => void
  redo: () => void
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

const emptyHistory = { pastCues: [], futureCues: [] }
const HISTORY_LIMIT = 100

function sameTranslation(a: Cue, b: Cue) {
  return a.translation === b.translation && a.translationStale === b.translationStale
    && a.translationEdited === b.translationEdited
}

/** Keep same-language translations of untouched Cues when replaying earlier edits. */
function historyAfterRefresh(current: Project, next: Project, { pastCues, futureCues }: State) {
  const before = current.cues ?? []
  const after = next.cues ?? []
  if (before === after || (!pastCues.length && !futureCues.length)) return {}
  if (current.targetLang !== next.targetLang || before.length !== after.length) return emptyHistory

  const changed = new Map<string, { previous: Cue; updated: Cue }>()
  for (const [index, previous] of before.entries()) {
    const updated = after[index]
    if (previous.id !== updated.id || previous.start !== updated.start
      || previous.end !== updated.end || previous.text !== updated.text) return emptyHistory
    if (!sameTranslation(previous, updated)) changed.set(previous.id, { previous, updated })
  }
  if (!changed.size) return {}

  const updateSnapshot = (cues: Cue[]) => cues.map((cue) => {
    const change = changed.get(cue.id)
    if (!change || cue.text !== change.previous.text || !sameTranslation(cue, change.previous)) return cue
    const { translation, translationStale, translationEdited } = change.updated
    return { ...cue, translation, translationStale, translationEdited }
  })
  return { pastCues: pastCues.map(updateSnapshot), futureCues: futureCues.map(updateSnapshot) }
}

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

function commitEdit(get: Get, set: Set, current: Project, fields: ProjectEdit, history?: Pick<State, 'pastCues' | 'futureCues'>) {
  revision++
  set({ ...history, current: { ...current, ...fields }, saveState: 'saving' })
  window.clearTimeout(saveTimer)
  saveTimer = window.setTimeout(() => void get().flush(), 1000)
}

function moveHistory(get: Get, set: Set, direction: 'undo' | 'redo') {
  const { current, startingJob, pastCues, futureCues } = get()
  if (!current || isRunning(current) || startingJob) return
  const source = direction === 'undo' ? pastCues : futureCues
  const cues = source.at(-1)
  if (!cues) return
  const previous = current.cues ?? []
  commitEdit(get, set, current, { cues }, direction === 'undo'
    ? { pastCues: pastCues.slice(0, -1), futureCues: [...futureCues, previous] }
    : { pastCues: [...pastCues, previous], futureCues: futureCues.slice(0, -1) })
}

async function submitJob(
  get: Get,
  set: Set,
  type: JobType,
  submit: (id: string) => Promise<{ jobId: string }>,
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
      const lastJob = { id: jobId, type, status: 'running', step: '', progress: 0, message: 'Starting', error: null } as const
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
  return submitJob(get, set, job.type, (id) => api.startJob(id, job))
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

  ...emptyHistory,

  edit: (fields) => {
    const { current, startingJob, pastCues } = get()
    if (!current || isRunning(current) || startingJob) return
    if (!fields.cues) {
      commitEdit(get, set, current, fields)
      return
    }
    const previous = current.cues ?? []
    commitEdit(get, set, current, fields, {
      pastCues: [...pastCues.slice(1 - HISTORY_LIMIT), previous],
      futureCues: [],
    })
  },
  undo: () => moveHistory(get, set, 'undo'),
  redo: () => moveHistory(get, set, 'redo'),
  flush: async () => {
    window.clearTimeout(saveTimer)
    saveTimer = undefined
    const closing = get().current
    if (!closing || get().saveState !== 'saving') return saving
    // Saves run one after another, each reading the Cues as the previous one left
    // them, so a new Cue is never given two IDs.
    saving = saving.then(async () => {
      const open = get().current
      const sent = open?.id === closing.id ? open : closing
      const sentRevision = revision
      try {
        const saved = await api.saveProject(sent.id, {
          name: sent.name,
          cues: sent.cues,
          displayMode: sent.displayMode,
          style: sent.style,
        }, true)
        const { current, pastCues, futureCues } = get()
        if (current?.id !== sent.id) return
        const rename = cueIdChanges(sent.cues ?? [], saved.cues ?? [])
        const rekey = (cues: Cue[]) => cues.map((cue) => {
          const id = rename.get(cue.id)
          return id ? { ...cue, id } : cue
        })
        const history = rename.size ? { pastCues: pastCues.map(rekey), futureCues: futureCues.map(rekey) } : {}
        if (revision === sentRevision) {
          set({ ...history, current: { ...current, ...saved, lastJob: current.lastJob }, saveState: 'saved' })
          return
        }
        if (rename.size && current.cues) set({ ...history, current: { ...current, cues: rekey(current.cues) } })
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
      set({ ...emptyHistory, saveState: 'saved', current: project, projects: [project, ...get().projects] })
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
      set({ ...emptyHistory, current: project, saveState: 'saved' })
    } catch (error) {
      set({ error: message(error) })
    }
  },
  generate: (language, target) => startJob(get, set, { type: 'generate', params: { language, target } }),
  translate: (params) => startJob(get, set, { type: 'translate', params }),
  polish: () => startJob(get, set, { type: 'polish' }),
  reviewPolish: async (action, suggestions) => {
    const current = get().current
    if (!current || isRunning(current) || get().startingJob) return
    set({ startingJob: true, error: null })
    try {
      if (get().saveState === 'failed') set({ saveState: 'saving' })
      await get().flush()
      if (get().current?.id !== current.id || get().saveState !== 'saved') return
      const reviewed = await api.reviewPolish(current.id, action, suggestions)
      const open = get().current
      if (open?.id === current.id) {
        latestRefresh++
        set({ ...historyAfterRefresh(open, reviewed, get()), current: reviewed })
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
  render: () =>
    startJob(get, set, { type: 'render', params: { displayMode: get().current?.displayMode ?? 'original' } }),
  retry: async () => {
    const job = get().current?.lastJob
    if (job?.status === 'failed' && job.params) {
      await submitJob(get, set, job.type, () => api.retryJob(job.id))
    }
  },
  refresh: async () => {
    const current = get().current
    if (!current) return
    const ticket = ++latestRefresh
    const startedRevision = revision
    const stale = () => ticket !== latestRefresh || get().current?.id !== current.id
    const polling = isRunning(current)
    try {
      // A Job that cannot be read (e.g. replaced from another tab) falls back to the Project.
      const job = polling ? await api.readJob(current.lastJob!.id).catch(() => null) : null
      // The finished Job's Cues live in the Project document.
      const next = job?.status === 'running' ? { ...current, lastJob: job } : await api.readProject(current.id)
      // Unsaved edits are newer than what the server holds.
      if (stale() || revision !== startedRevision || get().saveState !== 'saved') return
      // A successful poll clears the error left by an earlier failed one.
      const open = get().current
      if (open) set({ ...historyAfterRefresh(open, next, get()), current: next, ...(polling && { error: null }) })
    } catch (error) {
      if (!stale()) set({ error: message(error) })
    }
  },
  close: () => {
    void get().flush()
    set({ ...emptyHistory, current: null })
    void get().loadProjects()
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
