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
  deleteProject: async (id: string): Promise<void> => {
    await request(`/api/projects/${id}`, { method: 'DELETE' })
  },
  videoUrl: (id: string) => `/api/projects/${id}/video`,
}
