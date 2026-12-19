import { useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { CheckField, SelectField } from '@/components/fields'
import { Disclosure } from '@/components/Disclosure'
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
    <dl className="grid grid-cols-[1fr_auto] gap-x-2 gap-y-1 text-xs">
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
    <section aria-label={t('AI permissions & usage')} className="flex flex-col gap-3">
      <div className="flex flex-col gap-0.5">
        <h3 className="text-sm font-semibold">{t('AI permissions & usage')}</h3>
        <p className="text-muted-foreground text-xs">{t('Control what this Project may send to AI services.')}</p>
      </div>
      <Disclosure summary={t(open ? 'Hide details' : 'Show details')} onOpenChange={setOpen}>
        {open && (
          <div className="flex flex-col gap-3 pt-1 text-xs">
            {error && <Diagnostic detail={error} />}
            {!data && !error && <p role="status" className="text-muted-foreground">{t('Loading AI permissions…')}</p>}
            {destination && (
              <fieldset disabled={saving} className="flex min-w-0 flex-col gap-2">
                <legend className="mb-2 text-xs font-medium">{t('Allowed to send from this project')}</legend>
                <SelectField
                  label={t('AI destination')}
                  className="w-full"
                  value={destination.id}
                  onChange={setDestinationId}
                  options={data?.destinations.map((item) => ({ value: item.id, label: item.model })) ?? []}
                />
                <p className="text-muted-foreground break-all">{destination.endpoint}</p>
                <p className="text-muted-foreground">
                  {destination.tasks.map((task) => t(TASKS[task as keyof typeof TASKS])).join(' · ')}
                </p>
                <div className="grid grid-cols-2 gap-2">
                  {(Object.keys(DATA_TYPES) as AIDataType[]).map((kind) => (
                    <CheckField
                      key={kind}
                      label={t(DATA_TYPES[kind])}
                      checked={destination.grants.includes(kind)}
                      disabled={saving}
                      onChange={(checked) => void setGrant(destination.id, kind, checked)}
                    />
                  ))}
                </div>
              </fieldset>
            )}
            <div className="flex items-center justify-between gap-2 border-t pt-3">
              <h4 className="font-medium">{t('AI usage by model')}</h4>
              <Button variant="ghost" size="icon-sm" aria-label={t('Refresh AI usage')} title={t('Refresh AI usage')} disabled={saving} onClick={() => {
                setError(undefined)
                setReload(reload + 1)
              }}>
                <RefreshCw />
              </Button>
            </div>
            {data?.usage.length === 0 && <p className="text-muted-foreground">{t('No AI usage yet')}</p>}
            {data?.usage.map((entry) => (
              <div key={entry.destinationId} className="flex flex-col gap-1 rounded-md border p-2">
                <h5 className="font-medium break-words">{entry.model}</h5>
                <p className="text-muted-foreground break-all">{entry.endpoint}</p>
                <UsageMetrics entry={entry} />
              </div>
            ))}
          </div>
        )}
      </Disclosure>
    </section>
  )
}
