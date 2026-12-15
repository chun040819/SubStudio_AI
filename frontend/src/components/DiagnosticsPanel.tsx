import { useState } from 'react'
import { api, type CleanupPreview, type DiagnosticReport } from '@/api'
import { GlassDialog, GlassDialogClose, GlassDialogContent, GlassDialogDescription, GlassDialogTitle, GlassDialogTrigger } from '@/components/liquid-glass/glass-dialog'
import { UsageMetrics } from '@/components/ProjectAIPanel'
import { useI18n } from '@/lib/i18n'

const STORAGE = {
  source: 'Source media',
  projectState: 'Project state and history',
  asrRuns: 'ASR Runs',
  evidence: 'Visual evidence',
  jobData: 'Job data and checkpoints',
  exports: 'Exports',
  proxies: 'Review proxies',
  invalidCaches: 'Invalid caches',
  other: 'Other files',
} as const

const TASKS = {
  asr: 'Transcription', translation: 'Translation', vision: 'Vision',
  semantics: 'Semantics', planning: 'Planning', alignment: 'Alignment',
} as const

const CAPABILITIES = { images: 'Images', json: 'JSON', tools: 'Tool calls' } as const
const STATUS = { verified: 'Verified', unsupported: 'Unsupported', unknown: 'Unknown' } as const

const ALIGNMENT = { observed: 'Observed on saved Cues', unprobed: 'Unprobed', unavailable: 'Unavailable' } as const

export function DiagnosticsPanel() {
  const { language, t } = useI18n()
  const [report, setReport] = useState<DiagnosticReport>()
  const [preview, setPreview] = useState<CleanupPreview>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const [feedback, setFeedback] = useState<string>()

  const number = new Intl.NumberFormat(language, { maximumFractionDigits: 1 })
  const options = [[1024 ** 3, 'GiB'], [1024 ** 2, 'MiB'], [1024, 'KiB'], [1, 'B']] as const
  function size(bytes: number) {
    const [divisor, unit] = options.find(([minimum]) => bytes >= minimum) ?? options[3]
    return `${number.format(bytes / divisor)} ${unit}`
  }

  async function refresh(token?: string) {
    setBusy(true)
    setError(undefined)
    setFeedback(undefined)
    setPreview(undefined)
    try {
      if (token) {
        const { removed, skipped } = await api.cleanup(token)
        setFeedback(t('Removed {files} files ({size}). Skipped {skipped}.', {
          files: removed.files, size: size(removed.bytes), skipped,
        }))
      }
      const [next, cleanup] = await Promise.allSettled([api.diagnostics(), api.cleanupPreview()])
      if (next.status === 'fulfilled') setReport(next.value)
      if (cleanup.status === 'fulfilled') setPreview(cleanup.value)
      if (next.status === 'rejected') setError(t('Could not load diagnostics.'))
      else if (cleanup.status === 'rejected') setError(t('Could not preview cleanup.'))
    } catch {
      setError(t(token ? 'Cleanup could not finish. Refresh the preview.' : 'Could not load diagnostics.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <GlassDialog onOpenChange={(open) => { if (open && !busy) void refresh() }}>
      <GlassDialogTrigger size='sm'>{t('Diagnostics')}</GlassDialogTrigger>
      <GlassDialogContent className='!w-[min(36rem,calc(100%-2rem))] !max-w-none'>
        <GlassDialogTitle>{t('Diagnostics')}</GlassDialogTitle>
        <GlassDialogDescription>{t('Check components, AI usage and local storage.')}</GlassDialogDescription>
        <div className='min-h-0 space-y-4 overflow-y-auto overscroll-contain pr-2 text-sm'>
          {busy && <p role='status'>{t('Checking diagnostics…')}</p>}
          {error && <p className='text-destructive' role='alert'>{error}</p>}
          {feedback && <p role='status'>{feedback}</p>}
          {report && (
            <>
              <section className='space-y-2'>
                <h3 className='font-semibold'>{t('Component health')}</h3>
                <dl className='grid grid-cols-[1fr_auto] gap-x-4 gap-y-1'>
                  {([
                    ['FFmpeg', report.components.ffmpeg], ['libass', report.components.libass],
                    [t('VAD (silence detection)'), report.components.vad], [t('AI provider'), report.provider.ok],
                  ] as const).map(([label, ok]) => (
                    <div key={label} className='contents'>
                      <dt>{label}</dt><dd>{t(ok ? 'Available' : 'Unavailable')}</dd>
                    </div>
                  ))}
                  <dt>{t('Alignment')}</dt><dd>{t(ALIGNMENT[report.components.alignment])}</dd>
                  <dt>{t('Schema version')}</dt><dd>{report.schemaVersion}</dd>
                </dl>
                {Object.entries(report.projectSchemas).map(([version, count]) => (
                  <p key={version} className='text-muted-foreground'>{t('Schema {version} · {count} projects', { version, count })}</p>
                ))}
                {report.unreadableProjects > 0 && (
                  <p role='status'>{t('{count} projects could not be inspected.', { count: report.unreadableProjects })}</p>
                )}
                <details>
                  <summary className='cursor-pointer'>{t('Provider capabilities')}</summary>
                  <ul className='mt-2 space-y-1'>
                    {Object.entries(report.provider.tasks).map(([task, capabilities]) => (
                      <li key={task} className='break-words'>
                        {t(TASKS[task as keyof typeof TASKS])} · {report.provider.models[task]}
                        <span className='block text-muted-foreground'>
                          {Object.entries(capabilities).map(([name, status]) =>
                            `${t(CAPABILITIES[name as keyof typeof CAPABILITIES])} · ${t(STATUS[status])}`,
                          ).join(' / ') || t('Unprobed')}
                        </span>
                      </li>
                    ))}
                  </ul>
                </details>
              </section>
              <section className='space-y-2 border-t pt-3'>
                <h3 className='font-semibold'>{t('Local storage')}</h3>
                {preview && (
                  <div className='space-y-2 rounded-lg border p-3'>
                    <h4 className='font-medium'>{t('Cleanup preview')}</h4>
                    <p>{t('Proxies expire after 7 days. Invalid caches expire after 30 days.')}</p>
                    {preview.skipped > 0 && <p>{t('Some files could not be inspected.')}</p>}
                    <dl className='grid grid-cols-[1fr_auto] gap-x-4 gap-y-1'>
                      <dt>{t('Review proxies')}</dt><dd>{preview.proxies.files} · {size(preview.proxies.bytes)}</dd>
                      <dt>{t('Invalid caches')}</dt><dd>{preview.invalidCaches.files} · {size(preview.invalidCaches.bytes)}</dd>
                    </dl>
                    <button type='button' className='rounded-md border px-3 py-1.5 disabled:opacity-50'
                      disabled={busy || preview.proxies.files + preview.invalidCaches.files === 0}
                      onClick={() => void refresh(preview.token)}>
                      {t('Clean up expired files')}
                    </button>
                  </div>
                )}
                <dl className='grid grid-cols-[1fr_auto] gap-x-4 gap-y-1'>
                  {Object.entries(report.storage.categories).map(([category, bytes]) => (
                    <div className='contents' key={category}>
                      <dt>{t(STORAGE[category as keyof typeof STORAGE])}</dt><dd>{size(bytes)}</dd>
                    </div>
                  ))}
                  <dt>{t('Free disk space')}</dt>
                  <dd>{report.storage.freeBytes === null ? t('Not available') : size(report.storage.freeBytes)}</dd>
                </dl>
                {report.storage.scanErrors > 0 && <p>{t('Some files could not be inspected.')}</p>}
              </section>
              <section className='space-y-2 border-t pt-3'>
                <h3 className='font-semibold'>{t('AI usage by model')}</h3>
                {report.usage.length === 0 && <p>{t('No AI usage yet')}</p>}
                {report.usage.map((entry) => (
                  <details key={entry.model}>
                    <summary className='cursor-pointer break-words'>{entry.model} · {t('Provider calls')} {number.format(entry.calls)}</summary>
                    <UsageMetrics entry={entry} />
                  </details>
                ))}
              </section>
              <section className='space-y-2 border-t pt-3'>
                <h3 className='font-semibold'>{t('Recent Job failures')}</h3>
                {report.recentFailures.length === 0 && <p>{t('No recent Job failures.')}</p>}
                <ul className='space-y-1'>
                  {[...report.recentFailures].reverse().map((failure, index) => (
                    <li key={`${failure.jobId}-${index}`}>
                      {new Date(failure.at * 1000).toLocaleString(language)} · {failure.type} · {failure.jobId}
                    </li>
                  ))}
                </ul>
              </section>
            </>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 pt-2">
          <button type='button' className='text-sm underline underline-offset-2 disabled:opacity-50' disabled={busy} onClick={() => void refresh()}>{t('Refresh')}</button>
          <a className='text-sm underline underline-offset-2' href='/api/diagnostics?export=true' download>{t('Export sanitized logs')}</a>
          <GlassDialogClose className="ml-auto">{t('Close')}</GlassDialogClose>
        </div>
      </GlassDialogContent>
    </GlassDialog>
  )
}
