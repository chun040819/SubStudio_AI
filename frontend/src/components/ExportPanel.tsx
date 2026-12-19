import { useEffect, useState } from 'react'
import { CheckField, SelectField, TextField } from '@/components/fields'
import { api, type DisplayMode, type ExportCard, type ExportFormat, type ExportState } from '@/api'
import { Download } from 'lucide-react'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Progress } from '@/components/ui/progress'
import { formatDuration } from '@/lib/format'
import { useI18n } from '@/lib/i18n'

const FORMATS: ExportFormat[] = ['srt', 'vtt', 'ass', 'mp4']
const MODES: DisplayMode[] = ['original', 'translation', 'bilingual']

/** Ask for an export, review exactly what it will produce, approve it, watch it, then download. */
export function ExportPanel({ projectId, conversationId, revisionId, busy }: {
  projectId: string
  conversationId: string | undefined
  revisionId: string
  busy: boolean
}) {
  const { t } = useI18n()
  const [format, setFormat] = useState<ExportFormat>('srt')
  const [mode, setMode] = useState<DisplayMode>('original')
  const [filename, setFilename] = useState('')
  const [state, setState] = useState<ExportState>()
  const [replace, setReplace] = useState(false)
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string>()
  const running = state?.approved && !state.ready && state.job?.status !== 'failed' && state.job?.status !== 'cancelled'

  useEffect(() => {
    if (!state || !conversationId || !running) return
    const timer = setInterval(() => {
      api.readExport(projectId, conversationId, state.messageId).then(setState).catch((reason: Error) => setError(reason.message))
    }, 1000)
    return () => clearInterval(timer)
  }, [projectId, conversationId, state, running])

  const request = async () => {
    if (!conversationId) return
    setWorking(true)
    setError(undefined)
    setReplace(false)
    try {
      const made = await api.proposeExport(projectId, conversationId, {
        revisionId, format, displayMode: mode, ...(filename.trim() && { filename: filename.trim() }),
      })
      setState({ messageId: made.id, view: made.data.view, digest: made.data.digest, approved: false, ready: false, job: null })
    } catch (reason) {
      setError((reason as Error).message)
    } finally {
      setWorking(false)
    }
  }
  const approve = async () => {
    if (!conversationId || !state) return
    setWorking(true)
    setError(undefined)
    try {
      await api.approveExport(projectId, conversationId, state, revisionId, replace)
      setState(await api.readExport(projectId, conversationId, state.messageId))
    } catch (reason) {
      setError((reason as Error).message)
    } finally {
      setWorking(false)
    }
  }
  const card = state?.view
  const blocked = card ? card.blockers.map((blocker) => blocker === 'NO_TRANSLATION' ? t('No Translation to export') : t('No Cues to export')) : []
  return (
    <section aria-label={t('Export')} className="bg-card space-y-3 rounded-lg border p-3 text-sm">
      <p className="font-medium">{t('Export')}</p>
      <div className="flex flex-wrap items-end gap-2">
        <SelectField label={t('Format')} className="w-32" value={format} onChange={(value) => setFormat(value as ExportFormat)}
          options={FORMATS.map((item) => ({ value: item, label: item.toUpperCase() }))} />
        <SelectField label={t('Display Mode')} className="w-36" value={mode} onChange={(value) => setMode(value as DisplayMode)}
          options={MODES.map((item) => ({ value: item, label: item }))} />
        <TextField aria-label={t('Filename (optional)')} placeholder={t('Filename (optional)')} maxLength={120}
          className="min-w-32 flex-1" value={filename} onValueChange={(value) => setFilename(value)} />
        <Button disabled={busy || working || !conversationId || !!running} onClick={() => void request()}>
          {t('Request export')}
        </Button>
      </div>
      {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
      {state && card && <Card card={card} blocked={blocked} />}
      {state && card && !state.approved && (
        <div className="flex flex-col items-start gap-2">
          {card.overwrite.replacesPreviousRender && (
            <CheckField checked={replace} onChange={setReplace} label={t('Replace the previous rendered video')} />
          )}
          <Button
            size="sm"
            disabled={busy || working || card.blockers.length > 0 || (card.overwrite.replacesPreviousRender && !replace)}
            onClick={() => void approve()}
          >
            {t('Approve export')}
          </Button>
        </div>
      )}
      {state?.approved && state.job && !state.ready && state.job.status !== 'failed' && (
        <Progress aria-label={t('Rendering {percent}%', { percent: Math.round(state.job.progress * 100) })}
          value={state.job.progress * 100} />
      )}
      {state?.job?.status === 'failed' && <p role="alert" className="text-destructive">{t('Export failed: {reason}', { reason: state.job.error ?? '' })}</p>}
      {state?.ready && conversationId && card && (
        <Button asChild size="sm" variant="outline">
          <a href={api.exportDownloadUrl(projectId, conversationId, state.messageId)} download={card.filename}>
            <Download />{t('Download {name}', { name: card.filename })}
          </a>
        </Button>
      )}
    </section>
  )
}

function Card({ card, blocked }: { card: ExportCard; blocked: string[] }) {
  const { t } = useI18n()
  return (
    <div className="bg-muted/50 space-y-1 rounded-md border p-3" aria-label={t('Export {name}', { name: card.filename })}>
      <p className="font-medium break-all">{t('Export {name}', { name: card.filename })}</p>
      <p>{card.format.toUpperCase()} · {t('Language {language}', { language: card.language ?? '—' })} · {t('Display Mode {mode}', { mode: card.displayMode })}</p>
      <p>
        {t('Duration {length}', { length: formatDuration(card.durationSec) })}
        {card.resolution && <span> · {t('Resolution {size}', { size: `${card.resolution.width}×${card.resolution.height}` })}</span>}
      </p>
      {card.styleLimits.map((limit) => <p key={limit} className="text-muted-foreground">{limit}</p>)}
      {card.warnings.map((warning) => <p key={warning} className="text-muted-foreground">{warning}</p>)}
      <p>
        {card.overwrite.replacesPreviousRender
          ? t('The previous rendered video is replaced once this one finishes.')
          : t('Creates a new file. The source video is never overwritten.')}
      </p>
      {blocked.map((reason) => <p role="alert" key={reason} className="text-destructive">{reason}</p>)}
    </div>
  )
}
