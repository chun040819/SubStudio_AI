import { useEffect, useState } from 'react'
import { api, type DisplayMode, type ExportCard, type ExportFormat, type ExportState } from '@/api'
import { GlassButton } from '@/components/liquid-glass/glass-button'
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
    <section aria-label={t('Export')} className="space-y-2 rounded border p-2 text-sm">
      <p className="font-medium">{t('Export')}</p>
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label={t('Format')} className="rounded border bg-background p-1 text-xs" value={format}
          onChange={(event) => setFormat(event.target.value as ExportFormat)}>
          {FORMATS.map((item) => <option key={item} value={item}>{item.toUpperCase()}</option>)}
        </select>
        <select aria-label={t('Display Mode')} className="rounded border bg-background p-1 text-xs" value={mode}
          onChange={(event) => setMode(event.target.value as DisplayMode)}>
          {MODES.map((item) => <option key={item} value={item}>{item}</option>)}
        </select>
        <input aria-label={t('Filename (optional)')} placeholder={t('Filename (optional)')} maxLength={120}
          className="min-w-0 flex-1 rounded border bg-background p-1 text-xs" value={filename}
          onChange={(event) => setFilename(event.target.value)} />
        <GlassButton size="sm" material="tinted" disabled={busy || working || !conversationId || !!running} onClick={() => void request()}>
          {t('Request export')}
        </GlassButton>
      </div>
      {error && <p role="alert">{error}</p>}
      {state && card && <Card card={card} blocked={blocked} />}
      {state && card && !state.approved && (
        <div className="space-y-1">
          {card.overwrite.replacesPreviousRender && (
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={replace} onChange={(event) => setReplace(event.target.checked)} />
              {t('Replace the previous rendered video')}
            </label>
          )}
          <GlassButton
            size="sm" material="tinted"
            disabled={busy || working || card.blockers.length > 0 || (card.overwrite.replacesPreviousRender && !replace)}
            onClick={() => void approve()}
          >
            {t('Approve export')}
          </GlassButton>
        </div>
      )}
      {state?.approved && state.job && !state.ready && state.job.status !== 'failed' && (
        <progress aria-label={t('Rendering {percent}%', { percent: Math.round(state.job.progress * 100) })}
          className="w-full" value={state.job.progress} max={1} />
      )}
      {state?.job?.status === 'failed' && <p role="alert">{t('Export failed: {reason}', { reason: state.job.error ?? '' })}</p>}
      {state?.ready && conversationId && card && (
        <a className="underline" href={api.exportDownloadUrl(projectId, conversationId, state.messageId)} download={card.filename}>
          {t('Download {name}', { name: card.filename })}
        </a>
      )}
    </section>
  )
}

function Card({ card, blocked }: { card: ExportCard; blocked: string[] }) {
  const { t } = useI18n()
  return (
    <div className="space-y-0.5 rounded border p-2" aria-label={t('Export {name}', { name: card.filename })}>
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
      {blocked.map((reason) => <p role="alert" key={reason}>{reason}</p>)}
    </div>
  )
}
