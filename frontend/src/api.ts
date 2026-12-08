export type Cue = {
  id: string
  start: number
  end: number
  text: string
  translation: string | null
}

export type Job = {
  id: string
  type: 'generate'
  status: 'running' | 'done' | 'failed'
  step: string
  progress: number
  message: string
  error: string | null
}

export type SourceLanguage = 'auto' | 'zh' | 'en' | 'ja' | 'ko'

export const isRunning = (project: Project) => project.lastJob?.status === 'running'

export type Project = {
  id: string
  name: string
  createdAt: string
  updatedAt: string
  video: {
    file: string
    durationSec: number
    width: number
    height: number
    hasAudio: boolean
    codec: string
  }
  cues?: Cue[]
  lastJob?: Job
}

type Check = { ok: boolean; message: string }
export type Health = { ffmpeg: Check; apiKey: Check }

async function request(path: string, init?: RequestInit): Promise<Response> {
  const response = await fetch(path, init).catch(() => {
    throw new Error('Cannot reach the SubStudio backend. Is it running?')
  })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(body?.detail ?? `Request failed (HTTP ${response.status})`)
  }
  return response
}

export const api = {
  health: async (): Promise<Health> => (await request('/api/health')).json(),
  listProjects: async (): Promise<Project[]> => (await request('/api/projects')).json(),
  createProject: async (file: File): Promise<Project> => {
    const form = new FormData()
    form.append('file', file)
    return (await request('/api/projects', { method: 'POST', body: form })).json()
  },
  readProject: async (id: string): Promise<Project> => (await request(`/api/projects/${id}`)).json(),
  generate: async (id: string, language: SourceLanguage): Promise<{ jobId: string }> => {
    const response = await request(`/api/projects/${id}/jobs`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type: 'generate', params: { language } }),
    })
    return response.json()
  },
  readJob: async (jobId: string): Promise<Job> => (await request(`/api/jobs/${jobId}`)).json(),
  deleteProject: async (id: string): Promise<void> => {
    await request(`/api/projects/${id}`, { method: 'DELETE' })
  },
  videoUrl: (id: string) => `/api/projects/${id}/video`,
}
