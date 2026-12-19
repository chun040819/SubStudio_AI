import { useState } from 'react'
import { Activity, Download, RefreshCw } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Disclosure } from '@/components/Disclosure'
import { api, type CleanupPreview, type DiagnosticReport } from '@/api'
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
    <Dialog onOpenChange={(open) => { if (open && !busy) void refresh() }}>
      <DialogTrigger asChild>
        <Button variant='ghost' size='sm'><Activity />{t('Diagnostics')}</Button>
      </DialogTrigger>
      <DialogContent className='flex max-h-[calc(100dvh-2rem)] flex-col sm:max-w-xl'>
        <DialogHeader>
          <DialogTitle>{t('Diagnostics')}</DialogTitle>
          <DialogDescription>{t('Check components, AI usage and local storage.')}</DialogDescription>
        </DialogHeader>
        <div className='-mx-1 min-h-0 flex-1 space-y-5 overflow-y-auto overscroll-contain px-1 text-sm'>
          {busy && <p role='status' className='text-muted-foreground'>{t('Checking diagnostics…')}</p>}
          {error && <p className='text-destructive' role='alert'>{error}</p>}
          {feedback && <p role='status' className='text-success'>{feedback}</p>}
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
                      <dt className='text-muted-foreground'>{label}</dt>
                      <dd className='text-right'>
                        <Badge variant='outline' className={ok ? 'text-success' : 'text-destructive'}>{t(ok ? 'Available' : 'Unavailable')}</Badge>
                      </dd>
                    </div>
                  ))}
                  <dt className='text-muted-foreground'>{t('Alignment')}</dt><dd className='text-right'>{t(ALIGNMENT[report.components.alignment])}</dd>
                  <dt className='text-muted-foreground'>{t('Schema version')}</dt><dd className='text-right tabular-nums'>{report.schemaVersion}</dd>
                </dl>
                {Object.entries(report.projectSchemas).map(([version, count]) => (
                  <p key={version} className='text-muted-foreground'>{t('Schema {version} · {count} projects', { version, count })}</p>
                ))}
                {report.unreadableProjects > 0 && (
                  <p role='status' className='text-warning'>{t('{count} projects could not be inspected.', { count: report.unreadableProjects })}</p>
                )}
                <Disclosure summary={t('Provider capabilities')}>
                  <ul className='space-y-1'>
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
                </Disclosure>
              </section>
              <section className='space-y-2 border-t pt-4'>
                <h3 className='font-semibold'>{t('Local storage')}</h3>
                {preview && (
                  <div className='bg-muted/40 space-y-2 rounded-lg border p-3'>
                    <h4 className='font-medium'>{t('Cleanup preview')}</h4>
                    <p className='text-muted-foreground text-xs'>{t('Proxies expire after 7 days. Invalid caches expire after 30 days.')}</p>
                    {preview.skipped > 0 && <p>{t('Some files could not be inspected.')}</p>}
                    <dl className='grid grid-cols-[1fr_auto] gap-x-4 gap-y-1'>
                      <dt>{t('Review proxies')}</dt><dd className='text-right tabular-nums'>{preview.proxies.files} · {size(preview.proxies.bytes)}</dd>
                      <dt>{t('Invalid caches')}</dt><dd className='text-right tabular-nums'>{preview.invalidCaches.files} · {size(preview.invalidCaches.bytes)}</dd>
                    </dl>
                    <Button size='sm'
                      disabled={busy || preview.proxies.files + preview.invalidCaches.files === 0}
                      onClick={() => void refresh(preview.token)}>
                      {t('Clean up expired files')}
                    </Button>
                  </div>
                )}
                <dl className='grid grid-cols-[1fr_auto] gap-x-4 gap-y-1'>
                  {Object.entries(report.storage.categories).map(([category, bytes]) => (
                    <div className='contents' key={category}>
                      <dt className='text-muted-foreground'>{t(STORAGE[category as keyof typeof STORAGE])}</dt><dd className='text-right tabular-nums'>{size(bytes)}</dd>
                    </div>
                  ))}
                  <dt className='text-muted-foreground'>{t('Free disk space')}</dt>
                  <dd className='text-right tabular-nums'>{report.storage.freeBytes === null ? t('Not available') : size(report.storage.freeBytes)}</dd>
                </dl>
                {report.storage.scanErrors > 0 && <p>{t('Some files could not be inspected.')}</p>}
              </section>
              <section className='space-y-2 border-t pt-4'>
                <h3 className='font-semibold'>{t('AI usage by model')}</h3>
                {report.usage.length === 0 && <p className='text-muted-foreground'>{t('No AI usage yet')}</p>}
                {report.usage.map((entry) => (
                  <Disclosure key={entry.model} summary={`${entry.model} · ${t('Provider calls')} ${number.format(entry.calls)}`}>
                    <UsageMetrics entry={entry} />
                  </Disclosure>
                ))}
              </section>
              <section className='space-y-2 border-t pt-4'>
                <h3 className='font-semibold'>{t('Recent Job failures')}</h3>
                {report.recentFailures.length === 0 && <p className='text-muted-foreground'>{t('No recent Job failures.')}</p>}
                <ul className='space-y-1 text-xs'>
                  {[...report.recentFailures].reverse().map((failure, index) => (
                    <li key={`${failure.jobId}-${index}`} className='text-muted-foreground break-all'>
                      {new Date(failure.at * 1000).toLocaleString(language)} · {failure.type} · {failure.jobId}
                    </li>
                  ))}
                </ul>
              </section>
            </>
          )}
        </div>
        <DialogFooter className='sm:justify-between'>
          <div className='flex flex-wrap gap-2'>
            <Button variant='outline' size='sm' disabled={busy} onClick={() => void refresh()}><RefreshCw />{t('Refresh')}</Button>
            <Button variant='ghost' size='sm' asChild><a href='/api/diagnostics?export=true' download><Download />{t('Export sanitized logs')}</a></Button>
          </div>
          <DialogClose asChild><Button variant='outline' size='sm'>{t('Close')}</Button></DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
