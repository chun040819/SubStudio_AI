import { create } from 'zustand'
import { api, isRunning, type Health, type Project, type SourceLanguage } from '@/api'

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
  /** Fetch the open Project and, while its Job runs, its progress. */
  refresh: () => Promise<void>
}

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

// Only the newest refresh may write, so a slow older one cannot undo it.
let latestRefresh = 0

export const useStore = create<State>((set, get) => ({
  health: null,
  projects: [],
  current: null,
  uploading: false,
  error: null,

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
  open: (project) => set({ current: project, error: null }),
  generate: async (language) => {
    const id = get().current?.id
    if (!id) return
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
      if (stale()) return
      // A successful poll clears the error left by an earlier failed one.
      set(polling ? { current: next, error: null } : { current: next })
    } catch (error) {
      if (!stale()) set({ error: message(error) })
    }
  },
  close: () => {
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
