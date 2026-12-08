import { create } from 'zustand'
import { api, byStart, isNewCue, isRunning, type Cue, type Health, type Project, type SourceLanguage } from '@/api'

type State = {
  health: Health | null
  projects: Project[]
  /** The Project open in the workspace; null shows the home screen. */
  current: Project | null
  uploading: boolean
  error: string | null
  checkHealth: () => Promise<void>
  loadProjects: () => Promise<void>
  upload: (file: File) => Promise<void>
  open: (project: Project) => void
  close: () => void
  remove: (id: string) => Promise<void>
  generate: (language: SourceLanguage) => Promise<void>
  /** 'saving' covers both the 1 s debounce and the request in flight. */
  saveState: 'saved' | 'saving' | 'failed'
  /** Change the open Project's name or Cues; saved 1 s after the last edit. */
  edit: (fields: { name?: string; cues?: Cue[] }) => void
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

export const useStore = create<State>((set, get) => ({
  health: null,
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
        const saved = await api.saveProject(sent.id, { name: sent.name, cues: sent.cues })
        const current = get().current
        if (current?.id !== sent.id) return set({ saveState: 'saved' })
        if (revision === sentRevision) {
          set({ current: { ...current, ...saved, lastJob: current.lastJob }, saveState: 'saved' })
          return
        }
        // Edited meanwhile: keep the edits but adopt the IDs handed to new Cues.
        const cues = current.cues && adoptNewIds(sent.cues ?? [], saved.cues ?? [], current.cues)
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
  generate: async (language) => {
    const id = get().current?.id
    if (!id) return
    await get().flush()
    set({ error: null })
    try {
      const { jobId } = await api.generate(id, language)
      const current = get().current
      if (current?.id === id) {
        // Locks the workspace and starts polling even if the next request fails.
        const lastJob = { id: jobId, type: 'generate', status: 'running', step: '', progress: 0, message: 'Starting', error: null } as const
        set({ current: { ...current, lastJob } })
      }
    } catch (error) {
      set({ error: message(error) })
    }
    await get().refresh()
  },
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
