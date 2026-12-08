import { create } from 'zustand'
import { api, type Health, type Project } from '@/api'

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
}

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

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
