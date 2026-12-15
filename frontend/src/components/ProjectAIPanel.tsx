import { useEffect, useState } from 'react'
import { api, type AIDataType, type DiagnosticUsage, type Project, type ProjectAI } from '@/api'
import { Diagnostic } from '@/components/Diagnostic'
import { useI18n } from '@/lib/i18n'

const DATA_TYPES = {
  audio: 'Audio',
  subtitleText: 'Subtitle text',
  ocrText: 'OCR text',
  images: 'Images',
} as const

const TASKS = {
  asr: 'Transcription',
  translation: 'Translation',
  vision: 'Vision',
  semantics: 'Semantics',
  planning: 'Planning',
} as const

const METRICS = {
  calls: 'Provider calls',
  inputTokens: 'Input tokens',
  outputTokens: 'Output tokens',
  totalTokens: 'Total tokens',
  audioSeconds: 'Audio (seconds)',
  frames: 'Analyzed frames',
  inferenceSeconds: 'Inference (seconds)',
  cacheHits: 'Cache hits',
  points: 'Estimated points',
} as const

export function UsageMetrics({ entry }: { entry: DiagnosticUsage }) {
  const { t, language } = useI18n()
  const number = new Intl.NumberFormat(language, { maximumFractionDigits: 2 })
  return (
    <dl className="grid grid-cols-[1fr_auto] gap-x-2 gap-y-1">
      {(Object.keys(METRICS) as (keyof typeof METRICS)[]).map((metric) => (
        <div key={metric} className="contents">
          <dt className="text-muted-foreground">{t(METRICS[metric])}</dt>
          <dd className="text-right tabular-nums">
            {entry[metric] === null ? t('Not available') : number.format(entry[metric])}
          </dd>
        </div>
      ))}
    </dl>
  )
}

export function ProjectAIPanel({ project }: { project: Project }) {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)
  const [data, setData] = useState<ProjectAI>()
  const [destinationId, setDestinationId] = useState<string>()
  const [error, setError] = useState<string>()
  const [saving, setSaving] = useState(false)
  const [reload, setReload] = useState(0)
  const jobId = project.lastJob?.id
  const status = project.lastJob?.status

  useEffect(() => {
    if (!open || saving) return
    const controller = new AbortController()
    void api.readProjectAI(project.id, controller.signal).then((value) => {
      if (!controller.signal.aborted) setData(value)
    }).catch((reason: Error) => {
      if (!controller.signal.aborted) setError(reason.message)
    })
    return () => controller.abort()
  }, [open, saving, project.id, jobId, status, reload])

  async function setGrant(destination: string, kind: AIDataType, allowed: boolean) {
    setSaving(true)
    setError(undefined)
    try {
      setData(await api.setAIGrant(project.id, destination, kind, allowed))
    } catch (reason) {
      setError((reason as Error).message)
    } finally {
      setSaving(false)
    }
  }

  const destination = data?.destinations.find((item) => item.id === destinationId) ?? data?.destinations[0]
  return (
    <details className="border-y py-3" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer text-sm font-medium">{t('AI permissions & usage')}</summary>
      {open && (
        <div className="mt-3 space-y-3 text-xs">
          {error && <Diagnostic detail={error} />}
          {!data && !error && <p role="status">{t('Loading AI permissions…')}</p>}
          {destination && (
            <fieldset disabled={saving} className="min-w-0 space-y-2 rounded border p-2">
              <legend className="px-1 font-medium">{t('Allowed to send from this project')}</legend>
              <select
                aria-label={t('AI destination')}
                className="w-full rounded border bg-background p-1.5"
                value={destination.id}
                onChange={(event) => setDestinationId(event.target.value)}
              >
                {data?.destinations.map((item) => <option key={item.id} value={item.id}>{item.model}</option>)}
              </select>
              <p className="break-all text-muted-foreground">{destination.endpoint}</p>
              <p className="text-muted-foreground">
                {destination.tasks.map((task) => t(TASKS[task as keyof typeof TASKS])).join(' · ')}
              </p>
              {(Object.keys(DATA_TYPES) as AIDataType[]).map((kind) => (
                <label key={kind} className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={destination.grants.includes(kind)}
                    onChange={(event) => void setGrant(destination.id, kind, event.target.checked)}
                  />
                  {t(DATA_TYPES[kind])}
                </label>
              ))}
            </fieldset>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-medium">{t('AI usage by model')}</h3>
            <button type="button" className="underline underline-offset-2" disabled={saving} onClick={() => {
              setError(undefined)
              setReload(reload + 1)
            }}>
              {t('Refresh AI usage')}
            </button>
          </div>
          {data?.usage.length === 0 && <p className="text-muted-foreground">{t('No AI usage yet')}</p>}
          {data?.usage.map((entry) => (
            <div key={entry.destinationId} className="space-y-1 border-t pt-2">
              <h4 className="break-words font-medium">{entry.model}</h4>
              <p className="break-all text-muted-foreground">{entry.endpoint}</p>
              <UsageMetrics entry={entry} />
            </div>
          ))}
        </div>
      )}
    </details>
  )
}
