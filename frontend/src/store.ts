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
} from '@/api'

type State = {
  health: Health | null
  /** Presets and shared layout; null until loaded. */
  styles: StyleCatalog | null
  projects: Project[]
  /** The Project open in the workspace; null shows the home screen. */
  current: Project | null
  uploading: boolean
  error: string | null
  checkHealth: () => Promise<void>
  loadStyles: () => Promise<void>
  loadProjects: () => Promise<void>
  upload: (file: File) => Promise<void>
  open: (project: Project) => void
  close: () => void
  remove: (id: string) => Promise<void>
  /** Generate Cues, and translate them too when given a target. */
  generate: (language: SourceLanguage, target: TargetLanguage | null) => Promise<void>
  translate: (params: TranslateParams) => Promise<void>
  /** Burn the subtitles of the current Display Mode into an MP4. */
  render: () => Promise<void>
  /** 'saving' covers both the 1 s debounce and the request in flight. */
  saveState: 'saved' | 'saving' | 'failed'
  /** Change the open Project's name, Cues, Display Mode or Subtitle Style; saved 1 s after the last edit. */
  edit: (fields: ProjectEdit) => void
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

/** Give Cues added since `sent` was saved the IDs the server minted for them. */
function adoptNewIds(sent: Cue[], saved: Cue[], current: Cue[]): Cue[] {
  const known = new Set(sent.map((cue) => cue.id))
  const newIds = saved.map((cue) => cue.id).filter((id) => !known.has(id))
  const tmpIds = [...sent].sort(byStart).filter(isNewCue).map((cue) => cue.id)
  const rename = new Map(tmpIds.map((id, index) => [id, newIds[index]]))
  return current.map((cue) => (rename.has(cue.id) ? { ...cue, id: rename.get(cue.id)! } : cue))
}

type Get = () => State
type Set = (partial: Partial<State>) => void

async function startJob(get: Get, set: Set, job: Parameters<typeof api.startJob>[1]): Promise<void> {
  const id = get().current?.id
  if (!id) return
  // The Job reads the saved Project, so pending edits go first.
  await get().flush()
  set({ error: null })
  try {
    const { jobId } = await api.startJob(id, job)
    const current = get().current
    if (current?.id === id) {
      // Locks the workspace and starts polling even if the next request fails.
      const type: JobType = job.type
      const lastJob = { id: jobId, type, status: 'running', step: '', progress: 0, message: 'Starting', error: null } as const
      set({ current: { ...current, lastJob } })
    }
  } catch (error) {
    set({ error: message(error) })
  }
  await get().refresh()
}

export const useStore = create<State>((set, get) => ({
  health: null,
  styles: null,
  projects: [],
  current: null,
  uploading: false,
  error: null,
  saveState: 'saved',

  edit: (fields) => {
    const current = get().current
    if (!current || isRunning(current)) return
    revision++
    set({ current: { ...current, ...fields }, saveState: 'saving' })
    window.clearTimeout(saveTimer)
    saveTimer = window.setTimeout(() => void get().flush(), 1000)
  },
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
        })
        const current = get().current
        if (current?.id !== sent.id) return set({ saveState: 'saved' })
        if (revision === sentRevision) {
          set({ current: { ...current, ...saved, lastJob: current.lastJob }, saveState: 'saved' })
          return
        }
        // Edited meanwhile: keep the edits but adopt the IDs handed to new Cues
        // and the translation flags the server worked out.
        const flags = new Map((saved.cues ?? []).map((cue) => [cue.id, cue]))
        const cues =
          current.cues &&
          adoptNewIds(sent.cues ?? [], saved.cues ?? [], current.cues).map((cue) => {
            const known = flags.get(cue.id)
            return known ? { ...cue, translationStale: known.translationStale, translationEdited: known.translationEdited } : cue
          })
        set({ current: { ...current, cues } })
      } catch (error) {
        set({ saveState: 'failed', error: message(error) })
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
    set({ uploading: true, error: null })
    try {
      const project = await api.createProject(file)
      set({ current: project, projects: [project, ...get().projects] })
    } catch (error) {
      set({ error: message(error) })
    } finally {
      set({ uploading: false })
    }
  },
  open: (project) => set({ current: project, error: null, saveState: 'saved' }),
  generate: (language, target) => startJob(get, set, { type: 'generate', params: { language, target } }),
  translate: (params) => startJob(get, set, { type: 'translate', params }),
  render: () =>
    startJob(get, set, { type: 'render', params: { displayMode: get().current?.displayMode ?? 'original' } }),
  refresh: async () => {
    const current = get().current
    if (!current) return
    const ticket = ++latestRefresh
    const stale = () => ticket !== latestRefresh || get().current?.id !== current.id
    const polling = isRunning(current)
    try {
      // A Job that cannot be read (e.g. replaced from another tab) falls back to the Project.
      const job = polling ? await api.readJob(current.lastJob!.id).catch(() => null) : null
      // The finished Job's Cues live in the Project document.
      const next = job?.status === 'running' ? { ...current, lastJob: job } : await api.readProject(current.id)
      // Unsaved edits are newer than what the server holds.
      if (stale() || get().saveState !== 'saved') return
      // A successful poll clears the error left by an earlier failed one.
      set(polling ? { current: next, error: null } : { current: next })
    } catch (error) {
      if (!stale()) set({ error: message(error) })
    }
  },
  close: () => {
    void get().flush()
    set({ current: null })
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
