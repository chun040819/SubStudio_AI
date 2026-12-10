export type Cue = {
  /** `tmp_…` on a Cue added in the editor until the server gives it a real ID. */
  id: string
  start: number
  end: number
  text: string
  translation: string | null
  /** Owned by the server: set when the text changes after translating. */
  translationStale?: boolean
  /** Owned by the server: set when the Translation is changed by hand. */
  translationEdited?: boolean
}

/** Prefix of an ID the editor gives a Cue before the server mints a real one. */
export const NEW_CUE_PREFIX = 'tmp_'
export const isNewCue = (cue: Cue) => cue.id.startsWith(NEW_CUE_PREFIX)
export const byStart = (a: Cue, b: Cue) => a.start - b.start

export type Job = {
  id: string
  type: JobType
  status: 'running' | 'done' | 'failed'
  step: string
  progress: number
  message: string
  error: string | null
}

export type JobType = 'generate' | 'translate' | 'render'
export type SourceLanguage = 'auto' | 'zh' | 'en' | 'ja' | 'ko'
export type TargetLanguage = 'zh-TW' | 'en' | 'ja' | 'ko'
export const TARGET_LANGUAGES: [TargetLanguage, string][] = [
  ['zh-TW', 'Chinese (Taiwan)'],
  ['en', 'English'],
  ['ja', 'Japanese'],
  ['ko', 'Korean'],
]
export type DisplayMode = 'original' | 'translation' | 'bilingual'
export type RowOrder = 'originalFirst' | 'translationFirst'

export type PresetName = 'shortform' | 'lecture' | 'cinema'
export type FontName = 'Noto Sans TC' | 'Noto Serif TC'
export type Decoration = { type: 'outline'; width: number; color: string } | { type: 'box'; color: string; opacity: number }
/** Size (% of video height) and color of the original or Translation row. */
export type RowStyle = { sizePct: number; color: string }
/** Sizes, margins and Outline width are % of video height. */
export type SubtitleStyle = {
  preset: PresetName | 'custom'
  font: FontName
  bold: boolean
  position: 'top' | 'middle' | 'bottom'
  marginPct: number
  align: 'left' | 'center' | 'right'
  order: RowOrder
  decoration: Decoration
  original: RowStyle
  translation: RowStyle
}
/** Served by the backend, which owns the Presets and the default style. */
export type StyleCatalog = {
  presets: Record<PresetName, SubtitleStyle>
  default: PresetName
  layout: { sideMarginPct: number; boxPaddingPct: number; lineHeightEm: Record<FontName, number> }
}

export type TranslateParams = {
  target: TargetLanguage
  /** Only these Cues; left out, every Cue. */
  ids?: string[]
  /** Replace Translations edited by hand too. */
  overwriteEdited?: boolean
}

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
  sourceLang?: string | null
  targetLang?: TargetLanguage | null
  cues?: Cue[]
  displayMode?: DisplayMode
  style: SubtitleStyle
  /** The last burned-in MP4, once a Render Job has finished. */
  render?: { file: string; displayMode: DisplayMode }
  lastJob?: Job
}

export type ProjectEdit = { name?: string; cues?: Cue[]; displayMode?: DisplayMode; style?: SubtitleStyle }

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
  styles: async (): Promise<StyleCatalog> => (await request('/api/styles')).json(),
  listProjects: async (): Promise<Project[]> => (await request('/api/projects')).json(),
  createProject: async (file: File): Promise<Project> => {
    const form = new FormData()
    form.append('file', file)
    return (await request('/api/projects', { method: 'POST', body: form })).json()
  },
  readProject: async (id: string): Promise<Project> => (await request(`/api/projects/${id}`)).json(),
  startJob: async (
    id: string,
    job:
      | { type: 'generate'; params: { language: SourceLanguage; target: TargetLanguage | null } }
      | { type: 'translate'; params: TranslateParams }
      | { type: 'render'; params: { displayMode: DisplayMode } },
  ): Promise<{ jobId: string }> => {
    const response = await request(`/api/projects/${id}/jobs`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(job),
    })
    return response.json()
  },
  saveProject: async (id: string, edit: ProjectEdit): Promise<Project> => {
    // The flags are left out so the server keeps its own: a copy held here may predate them.
    const cues = edit.cues?.map(({ translationStale: _stale, translationEdited: _edited, ...cue }) =>
      isNewCue(cue) ? { ...cue, id: null } : cue,
    )
    const response = await request(`/api/projects/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...edit, cues }),
    })
    return response.json()
  },
  readJob: async (jobId: string): Promise<Job> => (await request(`/api/jobs/${jobId}`)).json(),
  deleteProject: async (id: string): Promise<void> => {
    await request(`/api/projects/${id}`, { method: 'DELETE' })
  },
  videoUrl: (id: string) => `/api/projects/${id}/video`,
  exportUrl: (id: string, kind: 'srt' | 'vtt' | 'ass', mode: DisplayMode) => `/api/projects/${id}/export/${kind}?mode=${mode}`,
  renderUrl: (id: string) => `/api/projects/${id}/render`,
}
