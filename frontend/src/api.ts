export type AIDataType = 'audio' | 'subtitleText' | 'ocrText' | 'images'

export type DiagnosticUsage = Omit<ProjectAI['usage'][number], 'endpoint' | 'destinationId'>
export type DiagnosticReport = {
  components: { ffmpeg: boolean; libass: boolean; vad: boolean; alignment: 'observed' | 'unprobed' | 'unavailable' }
  provider: {
    ok: boolean
    tasks: Record<string, Record<string, 'verified' | 'unsupported' | 'unknown'>>
    models: Record<string, string>
  }
  schemaVersion: number
  projectSchemas: Record<string, number>
  unreadableProjects: number
  storage: { categories: Record<string, number>; freeBytes: number | null; scanErrors: number }
  usage: DiagnosticUsage[]
  recentFailures: { jobId: string; type: string; at: number }[]
}
type CleanupCount = { files: number; bytes: number }
export type CleanupPreview = { proxies: CleanupCount; invalidCaches: CleanupCount; token: string; skipped: number }

export type ProjectAI = {
  destinations: {
    id: string
    endpoint: string
    model: string
    tasks: string[]
    grants: AIDataType[]
  }[]
  usage: {
    destinationId: string
    endpoint: string
    model: string
    calls: number
    inputTokens: number | null
    outputTokens: number | null
    totalTokens: number | null
    audioSeconds: number
    inferenceSeconds: number
    frames: number
    cacheHits: number
    points: number | null
  }[]
}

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
  /** Owned by the server: exact text occurrences that corrections must not change. */
  protectedRanges?: ProtectedRange[]
}

/** `start`/`end` are Unicode scalar offsets; `flagged` means the text changed ambiguously and no longer protects. */
export type ProtectedRange = {
  id: string
  cueId: string
  row: number
  start: number
  end: number
  text: string
  hash: string
  flagged: boolean
}

/** Prefix of an ID the editor gives a Cue before the server mints a real one. */
export const NEW_CUE_PREFIX = 'tmp_'
export const isNewCue = (cue: Cue) => cue.id.startsWith(NEW_CUE_PREFIX)
export const byStart = (a: Cue, b: Cue) => a.start - b.start

export type Job = {
  id: string
  type: JobType
  status: 'running' | 'pausing' | 'paused' | 'interrupted' | 'cancelled' | 'done' | 'failed'
  draftId?: string
  draftName?: string
  requiresRevalidation?: boolean
  step: string
  progress: number
  message: string
  error: string | null
  /** Present when the backend saved the settings needed to retry this Job. */
  params?: object
}

export type JobType = 'generate' | 'translate' | 'polish' | 'correct' | 'render'
export type JobAction = 'retry' | 'resume' | 'pause' | 'cancel' | 'discard'
export type SourceLanguage = 'auto' | 'zh' | 'en' | 'ja' | 'ko'
export type TargetLanguage = 'zh-TW' | 'en' | 'ja' | 'ko'
export const TARGET_LANGUAGES = [
  ['zh-TW', 'Chinese (Taiwan)'],
  ['en', 'English'],
  ['ja', 'Japanese'],
  ['ko', 'Korean'],
] as const satisfies ReadonlyArray<readonly [TargetLanguage, string]>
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
export type WordEffect = 'none' | 'fade' | 'pop' | 'colorReveal' | 'karaoke'
export type SemanticStyle = 'minimal' | 'social' | 'educational' | 'business' | 'podcast'
export type CaptionOptions = { semanticStyle: SemanticStyle; effect?: WordEffect }
export type CaptionSpan = {
  range: { start: number; end: number }
  properties: { color: string; bold: boolean; scale: number }
  effect: WordEffect
  timing: { start: number; end: number; words: { from: number; to: number; start: number; end: number }[] } | null
}
export type CaptionSpans = Record<string, Record<'original' | 'translation', CaptionSpan[]>>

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

export const isRunning = (project: Project) =>
  project.lastJob?.status === 'running' || project.lastJob?.status === 'pausing'

export const isProjectLocked = (project: Project) => isRunning(project) && !project.lastJob?.draftId

export type PolishSuggestions = Record<string, { original: string; text: string }>
export type CandidateGrade = 'Strong' | 'Moderate' | 'Weak' | 'Rejected'
export type CandidateType = 'term' | 'name' | 'homophone' | 'number' | 'other'
export type CandidateStatus = 'pending' | 'inspect' | 'accepted' | 'rejected' | 'blocked' | 'undone'
export type CandidateSource = {
  kind: 'frame' | 'glossary' | 'neighbour' | 'accepted'
  frameId?: string
  sourceUs?: number
  sameScene?: boolean
  excerpt?: string
  matched?: string
  region?: { x: number; y: number; width: number; height: number } | null
  playback?: { url: string; startUs: number; fragment: string }
  counted?: boolean
  canonical?: string
  text?: string
}
export type Candidate = {
  id: string
  cueId: string
  range: { start: number; end: number }
  original: string
  replacement: string
  proposedText: string | null
  type: CandidateType
  grade: CandidateGrade
  reasons: string[]
  sources: CandidateSource[]
  status: CandidateStatus
  stale: boolean
  cueStartUs: number
  cueEndUs: number
}
export type CandidateFilter = { grade?: CandidateGrade; type?: CandidateType; startUs?: number; endUs?: number }
export type ReadingLimits = {
  cjkPerLine: number
  latinPerLine: number
  lines: number
  minSeconds: number
  maxSeconds: number
  cjkPerSecond: number
  latinPerSecond: number
}
type SegmentCue = { id: string; start: number; end: number; text: string }
export type Segmentation = {
  revisionId: string
  digest: string
  limits: ReadingLimits
  changes: {
    changeId: string
    kind: 'split' | 'merge' | 'retime'
    before: SegmentCue[]
    after: (SegmentCue & {
      timing: 'aligned' | 'estimated' | 'kept'
      warnings: ('lineTooLong' | 'translationTooLong' | 'tooShort' | 'tooLong' | 'tooFast')[]
    })[]
    translationStale: boolean
  }[]
  warnings: { cueId: string; warnings: string[] }[]
}
export type SegmentationApply = { digest: string; changeIds: string[]; limits?: ReadingLimits }
export type PolishAction = 'accept' | 'revert'

export type ASRRun = {
  id: string
  createdAt: string
  model: string | null
  language: string | null
  cueCount: number
  rawAvailable: boolean
}

export type ASRGroup = {
  id: number
  kind: 'unchanged' | 'matched' | 'split' | 'merged' | 'uncertain'
  protected: boolean
  batchable: boolean
  before: (Cue & { importedText?: boolean })[]
  after: Cue[]
}

export type ASRComparison = { revisionId: string; groups: ASRGroup[] }
export type ASRApply = { mode: 'selected' | 'batch' | 'full'; groups?: number[]; confirmed?: boolean }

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
  polishSuggestions?: PolishSuggestions
  originalAsr?: 'unavailable'
  hasAsrRuns?: boolean
  displayMode?: DisplayMode
  style: SubtitleStyle
  /** The last burned-in MP4, once a Render Job has finished. */
  render?: { file: string; displayMode: DisplayMode }
  lastJob?: Job
  /** 0 while the Project is still a legacy JSON one; 1 once it lives in SQLite. */
  schemaVersion?: number
  revisionId?: string
  cutIntervals?: CutInterval[]
  canUndo?: boolean
  canRedo?: boolean
  /** Set on a list entry whose Project cannot be read; it carries only an ID and name. */
  unreadable?: string
}

export type ProjectEdit = { name?: string; cues?: Cue[]; displayMode?: DisplayMode; style?: SubtitleStyle }

export type CutInterval = { start: number; end: number }

type TimelineRange = { startUs: number; endUs: number }
type TimelineSelection = { ranges: TimelineRange[]; timeBase?: 'source' | 'preview' }
type TimelineAction = 'trim' | 'keep' | 'remove' | 'restore'
type TimelineEdit = TimelineSelection & { action: TimelineAction }
type TimelineMapping = {
  revisionId: string | null
  segments: { source: TimelineRange; preview: TimelineRange }[]
}
export type Timeline = TimelineMapping & {
  sourceDurationSec: number
  previewDurationSec: number
  cutIntervals: CutInterval[]
}

/** Soft audio fades beside each join; they never change timing. */
export type AudioFades = { enabled: boolean; ms: number }
export const DEFAULT_FADES: AudioFades = { enabled: true, ms: 10 }
export const fadeParams = (fades: AudioFades) => ({ audioFades: fades.enabled, audioFadeMs: fades.ms })

export type Join = {
  index: number
  previewUs: number
  fromSourceUs: number
  toSourceUs: number
  /** Preview Time to loop when reviewing the join: up to 2 s either side. */
  loop: { startUs: number; endUs: number }
}

export type Waveform = { hasAudio: boolean; sourceDurationSec: number; peaks: number[] }

export type TimelineImpact = {
  action: TimelineAction
  sourceRangesUs: [number, number][]
  beforeDurationUs: number
  afterDurationUs: number
  cutIntervals: CutInterval[]
  cues: {
    cueId: string
    status: 'kept' | 'trimmed' | 'split' | 'removed' | 'review'
    review: boolean
    translationStale: boolean
    text: string | null
  }[]
  warnings: string[]
}

export type FillerSelection = { terms: string[]; revisionId?: string; selectedIds?: string[] }
export type FillerReport = {
  revisionId: string
  candidates: {
    id: string
    cueId: string
    cueText: string
    term: string
    from: number
    to: number
    repeated: boolean
    reason: 'ALIGNMENT_REQUIRED' | 'CONTEXT_REQUIRED' | 'PARTIAL_WORD' | 'PROTECTED_TEXT' | 'OVERLAPPING_CUE' | null
    range: TimelineRange | null
  }[]
  impact: TimelineImpact | null
}

export type PausePacing = 'natural' | 'balanced' | 'fast' | 'custom'
export type PauseEdgeOptions = { thresholdSec?: number; retainSec?: number; confirmed?: boolean }
export type PauseOptions = {
  pacing?: PausePacing
  thresholdSec?: number
  retainSec?: number
  ranges?: TimelineRange[]
  opening?: PauseEdgeOptions
  closing?: PauseEdgeOptions
}
export type PauseCandidate = {
  id: string
  kind: 'pause' | 'opening' | 'closing'
  startUs: number
  endUs: number
  removeStartUs: number
  removeEndUs: number
  levelDb: number | null
  uncertain: boolean
  needsConfirmation: boolean
  reasons: string[]
  selected: boolean
}
export type PauseReport = {
  hasAudio: boolean
  pacing: PausePacing
  thresholdSec: number
  retainSec: number
  candidates: PauseCandidate[]
  selectedRangesUs: [number, number][]
  beforeDurationUs: number
  afterDurationUs: number
  warnings: string[]
}

type TranslationProposal = {
  targetLang: TargetLanguage
  cues: Pick<Cue, 'id' | 'text' | 'translation' | 'translationEdited' | 'translationStale'>[]
}

export type Draft = {
  id: string
  name: string
  version: number
  baseRevisionId: string
  retainedPauseSec: number
  cutIntervals: CutInterval[]
  selectedCutIds?: string[]
  timelineStep?: { action: TimelineAction; sourceRangesUs: [number, number][] }
  includeTranslations?: boolean
  translationProposal?: TranslationProposal
  evidence: { id: string; kind: string; file: string }[]
}

export type DraftState = { activeDraftId: string | null; drafts: Draft[] }
export type DraftEdit = Pick<Draft, 'version'> & Partial<Pick<Draft, 'name' | 'retainedPauseSec'>> & (
  | { cutIntervals?: CutInterval[]; timelineEdit?: never }
  | { cutIntervals?: never; timelineEdit: TimelineEdit }
)

type DraftApproval = {
  draftId: string
  draftVersion: number
  baseRevision: string
  digest: string
  approvalId: string
}

export type DraftPreview = {
  identity: DraftApproval
  translationProposal?: TranslationProposal
  beforeCutIntervals: CutInterval[]
  cutIntervals: CutInterval[]
  duration: { beforeUs: number; afterUs: number; timeBase: 'preview' }
  affectedIds: string[]
  eligible: boolean
  warnings: string[]
}

export type AssistantScope =
  | { all: true }
  | { cueIds: string[] }
  | { textRange: { cueId: string; start: number; end: number; text: string } }
  | { interval: { startUs: number; endUs: number; timeBase: 'source' | 'preview' } }
export type AssistantReference = {
  cueId: string
  row: 'original' | 'translation'
  startUs: number
  endUs: number
  timeBase: 'source'
  matched?: string
  matches: number
  excerpt: { text: string; from: number; to: number }
}
export type AssistantReason =
  | 'noTarget' | 'ambiguousPrior' | 'ambiguousPlayhead' | 'stalePrior' | 'staleTarget'
  | 'staleSelection' | 'emptySelection' | 'draftChanged'
type AssistantEditPreview = {
  status: 'ok' | 'needsApproval' | 'needsInput' | 'failed'
  affectedIds: string[]
  warnings: string[]
  error?: { message: string }
  result?: {
    reason?: string
    digest?: string
    changes?: { cueId: string; before: unknown; after: unknown; flagsBefore?: unknown; flagsAfter?: unknown }[]
    fields?: { targetLang?: string }
    correctionReview?: string[]
  }
}
export type AssistantMessage = {
  id: string
  role: 'user' | 'assistant'
  kind: 'text' | 'search' | 'target' | 'needsInput' | 'toolResult' | 'editApplied' | 'plan' | 'exportProposal'
    | 'exportApproved' | 'reversalApplied'
  body: string
  data: {
    reason?: AssistantReason
    source?: string
    count?: number
    total?: number
    truncated?: boolean
    query?: string
    envelope?: AssistantEditPreview
    candidateTotal?: number
    cueTotal?: number
    callId?: string
    planId?: string
  }
  revisionId: string
  draftId: string | null
  targetRefs: AssistantReference[]
  ordinal: number
}
export type PlanStep = {
  id: string
  tool: 'find_pauses' | 'find_fillers' | 'translate_cues' | 'highlight_terms'
  args: Record<string, unknown>
  dependsOn: string[]
  state: 'pending' | 'done' | 'failed'
  attempts: number
  blockedBy: string | null
  error: { code: string; message: string; retryable: boolean } | null
  result: { count: number; target?: string; terms?: string[]; hasAudio?: boolean; warnings?: string[] } | null
}
export type PlanCut = {
  id: string
  stepId: string
  kind: 'pause' | 'opening' | 'closing' | 'filler'
  startUs: number | null
  endUs: number | null
  durationUs: number | null
  selectable: boolean
  selected: boolean
  uncertain: boolean
  needsConfirmation: boolean
  reasons: string[]
  term?: string
  cueText?: string
}
export type PlanView = {
  id: string
  planId: string
  version: number
  status: 'ready' | 'paused' | 'failed' | 'discarded' | 'committed'
  baseRevision: string
  stale: boolean
  request: string
  steps: PlanStep[]
  pause: { reason: string; message: string; resumable: boolean } | null
  usage: { calls: number; replans: number; retries: number }
  limits: { calls: number; replans: number; retries: number }
  cuts: { cards: PlanCut[]; selectedIds: string[]; beforeDurationUs: number; afterDurationUs: number } | null
  changes: { cueId: string }[]
  blockers: string[]
  warnings: string[]
  digest: string | null
  empty: boolean
}
export type PlanAction =
  | { action: 'select'; cutIds: string[] }
  | { action: 'retry'; stepId?: string }
  | { action: 'resume' }
  | { action: 'removeStep'; stepId: string }
  | { action: 'revalidate'; revisionId: string }
  | { action: 'discard' }
  | { action: 'commit'; digest: string; draftId: string | null }
export type ReversalStep = {
  id: string
  tool: PlanStep['tool']
  state: 'active' | 'reversed'
  dependents: string[]
}
export type Reversal = {
  planId: string
  revisionId: string
  steps: ReversalStep[]
  active: string[]
  requires: string[]
  blockers: string[]
  conflicts: string[]
  changes: { cueId: string }[]
  cuts: { beforeDurationUs: number; afterDurationUs: number; changed: boolean } | null
  digest: string | null
  empty: boolean
}
export type ExportFormat = 'srt' | 'vtt' | 'ass' | 'mp4'
export type ExportCard = {
  format: ExportFormat
  language: string | null
  displayMode: DisplayMode
  filename: string
  durationSec: number
  resolution: { width: number; height: number } | null
  hasAudio: boolean | null
  styleLimits: string[]
  overwrite: { output: 'new'; replacesPreviousRender: boolean; previousDisplayMode: string | null; sourceProtected: boolean }
  warnings: string[]
  blockers: string[]
}
export type ExportState = {
  messageId: string
  view: ExportCard
  digest: string
  approved: boolean
  ready: boolean
  job: { id: string; status: string; progress: number; message: string | null; error: string | null } | null
}
export type Conversation = { id: string; title: string; summary: string; updatedAt: string; messageCount: number }
export type AssistantTurn = {
  conversation: Conversation
  user: AssistantMessage
  assistant: AssistantMessage
  toolResult?: AssistantMessage
  plan?: PlanView
  context: { revisionId: string; draft: { id: string; name: string | null } | null; draftChanged: boolean }
}
export type AssistantSend = {
  text: string
  edit?: boolean
  revisionId: string
  draftId?: string | null
  scope?: AssistantScope
  playheadUs?: number
  search?: { query: string; mode: 'literal' | 'term' }
}

type Check = { ok: boolean; message: string }
export type Health = { ffmpeg: Check; apiKey: Check }

const BACKEND_UNREACHABLE = 'Cannot reach the SubStudio backend. Is it running?'

async function createProject(file: File, onProgress: (percent: number) => void): Promise<Project> {
  if (!/\.(mp4|mov|webm)$/i.test(file.name)) throw new Error('Only MP4, MOV or WebM video is supported')

  const form = new FormData()
  form.append('file', file)
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.floor((100 * event.loaded) / event.total))
    }
    xhr.upload.onload = () => onProgress(100)
    xhr.open('POST', '/api/projects')
    xhr.responseType = 'json'
    xhr.onload = () => {
      if (xhr.status === 201 && xhr.response?.id) resolve(xhr.response)
      else reject(new Error(xhr.response?.detail ?? `Upload failed (HTTP ${xhr.status})`))
    }
    xhr.onerror = () => reject(new Error(BACKEND_UNREACHABLE))
    xhr.onabort = () => reject(new Error('The upload was interrupted. Try again.'))
    onProgress(0)
    xhr.send(form)
  })
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  const response = await fetch(path, init).catch(() => {
    throw new Error(BACKEND_UNREACHABLE)
  })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(body?.detail ?? `Request failed (HTTP ${response.status})`)
  }
  return response
}

async function draftRequest(id: string, path = '', method = 'GET', body?: object): Promise<DraftState> {
  return (await request(`/api/projects/${id}/drafts${path}`, {
    method,
    ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  })).json()
}

function captionQuery(options: CaptionOptions, values: Record<string, string>) {
  return new URLSearchParams({ ...values, semanticStyle: options.semanticStyle, ...(options.effect && { effect: options.effect }) })
}

export const api = {
  diagnostics: async (): Promise<DiagnosticReport> => (await request('/api/diagnostics')).json(),
  cleanupPreview: async (): Promise<CleanupPreview> => (await request('/api/storage/cleanup', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ dryRun: true }),
  })).json(),
  cleanup: async (token: string): Promise<{ removed: CleanupCount; skipped: number }> =>
    (await request('/api/storage/cleanup', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ dryRun: false, token }),
    })).json(),
  health: async (): Promise<Health> => (await request('/api/health')).json(),
  styles: async (): Promise<StyleCatalog> => (await request('/api/styles')).json(),
  listProjects: async (): Promise<Project[]> => (await request('/api/projects')).json(),
  createProject,
  readProjectAI: async (id: string, signal?: AbortSignal): Promise<ProjectAI> =>
    (await request(`/api/projects/${id}/ai`, { signal })).json(),
  setAIGrant: async (id: string, destination: string, kind: AIDataType, allowed: boolean): Promise<ProjectAI> =>
    (await request(`/api/projects/${id}/ai/grants/${destination}/${kind}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ allowed }),
    })).json(),
  listConversations: async (id: string): Promise<{ items: Conversation[] }> =>
    (await request(`/api/projects/${id}/conversations`)).json(),
  createConversation: async (id: string): Promise<Conversation> =>
    (await request(`/api/projects/${id}/conversations`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    })).json(),
  readConversation: async (
    id: string, conversationId: string, after = 0,
  ): Promise<{ conversation: Conversation; items: AssistantMessage[]; nextCursor: number | null }> =>
    (await request(`/api/projects/${id}/conversations/${conversationId}/messages?after=${after}`)).json(),
  readTarget: async (
    id: string, conversationId: string, after = 0,
  ): Promise<{ items: AssistantReference[]; total: number; nextOffset: number | null }> =>
    (await request(`/api/projects/${id}/conversations/${conversationId}/target?after=${after}`)).json(),
  sendMessage: async (id: string, conversationId: string, body: AssistantSend): Promise<AssistantTurn> =>
    (await request(`/api/projects/${id}/conversations/${conversationId}/messages`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })).json(),
  approveAssistantEdit: async (
    id: string, conversationId: string, messageId: string, digest: string, draftId: string | null,
  ): Promise<AssistantMessage> =>
    (await request(`/api/projects/${id}/conversations/${conversationId}/approvals`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ messageId, digest, draftId }),
    })).json(),
  readPlan: async (id: string, conversationId: string, planId: string): Promise<PlanView> =>
    (await request(`/api/projects/${id}/conversations/${conversationId}/plans/${planId}`)).json(),
  actOnPlan: async (
    id: string, conversationId: string, plan: PlanView, action: PlanAction,
  ): Promise<{ plan: PlanView; receipt?: AssistantMessage } | PlanView> =>
    (await request(`/api/projects/${id}/conversations/${conversationId}/plans/${plan.planId}/actions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ do: { ...action, expectedVersion: plan.version } }),
    })).json(),
  previewReversal: async (id: string, conversationId: string, planId: string, stepIds: string[] = []): Promise<Reversal> =>
    (await request(`/api/projects/${id}/conversations/${conversationId}/plans/${planId}/reversal?${
      new URLSearchParams(stepIds.map((step) => ['stepIds', step]))}`)).json(),
  reversePlanSteps: async (
    id: string, conversationId: string, planId: string, stepIds: string[], preview: Reversal,
  ): Promise<{ receipt: AssistantMessage; reversal: Reversal }> =>
    (await request(`/api/projects/${id}/conversations/${conversationId}/plans/${planId}/reversal`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ stepIds, digest: preview.digest, revisionId: preview.revisionId }),
    })).json(),
  proposeExport: async (
    id: string, conversationId: string,
    body: { revisionId: string; format: ExportFormat; displayMode?: DisplayMode; filename?: string },
  ): Promise<AssistantMessage & { data: { view: ExportCard; digest: string } }> =>
    (await request(`/api/projects/${id}/conversations/${conversationId}/exports`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })).json(),
  approveExport: async (
    id: string, conversationId: string, state: Pick<ExportState, 'messageId' | 'digest'>, revisionId: string, replacePrevious: boolean,
  ): Promise<AssistantMessage> =>
    (await request(`/api/projects/${id}/conversations/${conversationId}/exports/approve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ messageId: state.messageId, digest: state.digest, revisionId, replacePrevious }),
    })).json(),
  readExport: async (id: string, conversationId: string, messageId: string): Promise<ExportState> =>
    (await request(`/api/projects/${id}/conversations/${conversationId}/exports/${messageId}`)).json(),
  exportDownloadUrl: (id: string, conversationId: string, messageId: string) =>
    `/api/projects/${id}/conversations/${conversationId}/exports/${messageId}/download`,
  clearConversation: async (id: string, conversationId: string): Promise<void> => {
    await request(`/api/projects/${id}/conversations/${conversationId}`, { method: 'DELETE' })
  },
  readTimeline: async (id: string): Promise<Timeline> => (await request(`/api/projects/${id}/timeline`)).json(),
  mapTimeline: async (id: string, selection: TimelineSelection): Promise<TimelineMapping> =>
    (await request(`/api/projects/${id}/timeline/map`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(selection),
    })).json(),
  readWaveform: async (id: string, buckets: number, signal?: AbortSignal): Promise<Waveform> =>
    (await request(`/api/projects/${id}/timeline/waveform?buckets=${buckets}`, { signal })).json(),
  timelineJoins: async (id: string, signal?: AbortSignal): Promise<{ joins: Join[]; previewDurationSec: number }> =>
    (await request(`/api/projects/${id}/timeline/joins`, { signal })).json(),
  /** A small MP4 of the edit around one join, generated on demand with the same captions as the export. */
  editProxy: async (id: string, mode: DisplayMode, options: CaptionOptions, fades: AudioFades, loop: Join['loop'], signal: AbortSignal) => {
    const query = captionQuery(options, {
      displayMode: mode, startUs: String(loop.startUs), endUs: String(loop.endUs),
      audioFades: String(fades.enabled), audioFadeMs: String(fades.ms),
    })
    const response = await request(`/api/projects/${id}/timeline/proxy?${query}`, { signal })
    return response.blob()
  },
  timelineImpact: async (id: string, edit: TimelineEdit, signal?: AbortSignal): Promise<TimelineImpact> =>
    (await request(`/api/projects/${id}/timeline/impact`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(edit),
      signal,
    })).json(),
  reviewFillers: async (id: string, selection: FillerSelection): Promise<FillerReport> =>
    (await request(`/api/projects/${id}/fillers`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(selection),
    })).json(),
  stageFillers: async (id: string, selection: Required<FillerSelection>, name: string, requestKey: string): Promise<DraftState> =>
    (await request(`/api/projects/${id}/fillers/draft`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Idempotency-Key': requestKey },
      body: JSON.stringify({ ...selection, name }),
    })).json(),
  detectPauses: async (id: string, options: PauseOptions, signal?: AbortSignal): Promise<PauseReport> =>
    (await request(`/api/projects/${id}/pauses`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(options),
      signal,
    })).json(),
  readDrafts: (id: string) => draftRequest(id),
  createDraft: (id: string, name: string) => draftRequest(id, '', 'POST', { name }),
  duplicateDraft: (id: string, draftId: string, name: string) =>
    draftRequest(id, `/${draftId}/duplicate`, 'POST', { name }),
  selectDraft: (id: string, draftId: string | null) => draftRequest(id, '/active', 'PUT', { draftId }),
  editDraft: (id: string, draftId: string, edit: DraftEdit) => draftRequest(id, `/${draftId}`, 'PATCH', edit),
  discardDraft: (id: string, draftId: string) => draftRequest(id, `/${draftId}`, 'DELETE'),
  revalidateDraft: async (id: string, draft: Draft, currentRevision: string): Promise<DraftState> =>
    (await request(`/api/projects/${id}/drafts/${draft.id}/revalidate`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Idempotency-Key': `${draft.version}:${currentRevision}`,
      },
      body: JSON.stringify({ expectedDraftVersion: draft.version, currentRevision }),
    })).json(),
  selectDraftChanges: (id: string, draft: Draft, selectedChangeIds: string[]) =>
    draftRequest(id, `/${draft.id}/selection`, 'PUT', { expectedDraftVersion: draft.version, selectedChangeIds }),
  previewDraft: async (id: string, draft: Draft, selectedChangeIds: string[]): Promise<DraftPreview> =>
    (await request(`/api/projects/${id}/drafts/${draft.id}/preview`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() },
      body: JSON.stringify({
        expectedDraftVersion: draft.version, baseRevision: draft.baseRevisionId, selectedChangeIds,
      }),
    })).json(),
  commitDraft: async (id: string, approval: DraftApproval): Promise<void> => {
    await request(`/api/projects/${id}/drafts/${approval.draftId}/commit`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'If-Match': `"${approval.baseRevision}"`,
        'Idempotency-Key': approval.approvalId,
      },
      body: JSON.stringify(approval),
    })
  },
  /** Imports a legacy Project into SQLite on first open, then returns it. */
  openProject: async (id: string): Promise<Project> =>
    (await request(`/api/projects/${id}/open`, { method: 'POST' })).json(),
  readProject: async (id: string): Promise<Project> => (await request(`/api/projects/${id}`)).json(),
  startJob: async (
    id: string,
    job:
      | { type: 'generate'; params: { language: SourceLanguage; target: TargetLanguage | null } }
      | { type: 'translate'; params: TranslateParams; draftId?: string }
      | { type: 'polish' }
      | { type: 'correct'; params: { cueIds: string[] } }
      | { type: 'render'; params: CaptionOptions & { displayMode: DisplayMode } & ReturnType<typeof fadeParams> },
  ): Promise<{ jobId: string }> => {
    const response = await request(`/api/projects/${id}/jobs`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(job),
    })
    return response.json()
  },
  continueJob: async (jobId: string, action: 'retry' | 'resume'): Promise<{ jobId: string }> =>
    (await request(`/api/jobs/${jobId}/${action}`, { method: 'POST' })).json(),
  stopJob: async (jobId: string, action: 'pause' | 'cancel' | 'discard'): Promise<void> => {
    await request(`/api/jobs/${jobId}/${action}`, { method: 'POST' })
  },
  readASRRuns: async (id: string): Promise<{ originalRawAvailable: boolean; runs: ASRRun[] }> =>
    (await request(`/api/projects/${id}/runs`)).json(),
  compareASRRun: async (id: string, runId: string, base: string, revisionId: string, signal: AbortSignal): Promise<ASRComparison> =>
    (await request(`/api/projects/${id}/runs/${runId}/diff?${new URLSearchParams({ revisionId, ...(base && { baseRunId: base }) })}`, { signal })).json(),
  applyASRRun: async (id: string, runId: string, decision: ASRApply, revisionId: string): Promise<Project> =>
    (await request(`/api/projects/${id}/runs/${runId}/apply`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID(), 'If-Match': `"${revisionId}"` },
      body: JSON.stringify(decision),
    })).json(),
  listCandidates: async (id: string, filter: CandidateFilter = {}): Promise<Candidate[]> => {
    const query = new URLSearchParams()
    for (const [key, value] of Object.entries(filter)) if (value !== undefined) query.set(key, String(value))
    const body: { items: Candidate[] } = await (await request(`/api/projects/${id}/candidates?${query}`)).json()
    return body.items
  },
  previewSegmentation: async (id: string, limits?: ReadingLimits): Promise<Segmentation> =>
    (await request(`/api/projects/${id}/segmentation/preview`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ limits }),
    })).json(),
  applySegmentation: async (id: string, decision: SegmentationApply, revisionId: string): Promise<Project> =>
    (await request(`/api/projects/${id}/segmentation/apply`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'If-Match': `"${revisionId}"` },
      body: JSON.stringify(decision),
    })).json(),
  reviewCandidates: async (
    id: string,
    decision: { action: 'accept' | 'reject'; candidateIds: string[]; confirmCount?: number; edits?: Record<string, string> },
    revisionId: string,
  ): Promise<Project> =>
    (await request(`/api/projects/${id}/candidates/review`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'If-Match': `"${revisionId}"` },
      body: JSON.stringify(decision),
    })).json(),
  undoCandidate: async (id: string, candidateId: string, revisionId: string): Promise<Project> =>
    (await request(`/api/projects/${id}/candidates/${candidateId}/undo`, {
      method: 'POST',
      headers: { 'If-Match': `"${revisionId}"` },
    })).json(),
  reviewPolish: async (id: string, action: PolishAction, suggestions: PolishSuggestions, revisionId: string): Promise<Project> =>
    (await request(`/api/projects/${id}/polish/review`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'If-Match': `"${revisionId}"` },
      body: JSON.stringify({ action, suggestions }),
    })).json(),
  saveProject: async (id: string, edit: ProjectEdit, revisionId: string): Promise<Project> => {
    const cues = edit.cues?.map(({ translationStale, translationEdited, ...cue }) => ({
      ...cue,
      id: isNewCue(cue) ? null : cue.id,
      translationStale,
      translationEdited,
    }))
    const response = await request(`/api/projects/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', 'If-Match': `"${revisionId}"` },
      body: JSON.stringify({ ...edit, cues, restoreCueFlags: true }),
    })
    return response.json()
  },
  moveHistory: async (id: string, direction: 'undo' | 'redo', revisionId: string): Promise<Project> =>
    (await request(`/api/projects/${id}/history/${direction}`, {
      method: 'POST',
      headers: { 'If-Match': `"${revisionId}"` },
    })).json(),
  /** `start`/`end` are the browser's UTF-16 selection offsets in `text`, the Cue text the user saw. */
  protectText: async (id: string, cueId: string, revisionId: string, selection: { start: number; end: number; text: string }): Promise<Project> =>
    (await request(`/api/projects/${id}/cues/${cueId}/protections`, {
      method: 'POST',
      headers: { 'If-Match': `"${revisionId}"`, 'Content-Type': 'application/json' },
      body: JSON.stringify(selection),
    })).json(),
  unlockText: async (id: string, cueId: string, protectionId: string, revisionId: string): Promise<Project> =>
    (await request(`/api/projects/${id}/cues/${cueId}/protections/${protectionId}`, {
      method: 'DELETE',
      headers: { 'If-Match': `"${revisionId}"` },
    })).json(),
  activeJob: async (): Promise<{ projectId: string; job: Job } | null> =>
    (await request('/api/jobs/active')).json(),
  readJob: async (jobId: string): Promise<Job> => (await request(`/api/jobs/${jobId}`)).json(),
  deleteProject: async (id: string): Promise<void> => {
    await request(`/api/projects/${id}`, { method: 'DELETE' })
  },
  videoUrl: (id: string) => `/api/projects/${id}/video`,
  captionSpans: async (id: string, mode: DisplayMode, options: CaptionOptions, signal: AbortSignal): Promise<CaptionSpans> =>
    (await request(`/api/projects/${id}/caption-spans?${captionQuery(options, { displayMode: mode })}`, { signal })).json(),
  precisePreview: async (id: string, mode: DisplayMode, options: CaptionOptions, at: number, signal: AbortSignal) => {
    const response = await request(`/api/projects/${id}/precise-preview?${captionQuery(options, { displayMode: mode, at: String(at) })}`, { signal })
    return { clip: await response.blob(), start: Number(response.headers.get('X-Preview-Start')) }
  },
  exportUrl: (id: string, kind: 'srt' | 'vtt' | 'ass', mode: DisplayMode, options: CaptionOptions) =>
    `/api/projects/${id}/export/${kind}?${captionQuery(options, { mode })}`,
  renderUrl: (id: string) => `/api/projects/${id}/render`,
}
